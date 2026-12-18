/* tft.c -- see tft.h. */

#include "tft.h"
#include "tft_ui.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>

#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_heap_caps.h"

#define TFT_HOST      SPI2_HOST
#define PIN_SCLK      GPIO_NUM_14
#define PIN_MOSI      GPIO_NUM_13
#define PIN_MISO      GPIO_NUM_23
#define PIN_CS        GPIO_NUM_22
#define PIN_DC        GPIO_NUM_4
#define PIN_RST       GPIO_NUM_16
#define PIN_TOUCH_CS  GPIO_NUM_32

/* Reads are slow on these controllers (an ILI9341 read cycle is 150 ns), so the
 * ID is read at 4 MHz.  Drawing goes through the GPIO matrix -- only 13 and 14
 * of these pins are HSPI's own -- which is good for about 26 MHz; 20 leaves
 * margin for breadboard wires. */
#define READ_HZ       (4 * 1000 * 1000)
#define WRITE_HZ      (20 * 1000 * 1000)
/* TFT TEST SLOW: for long breadboard jumpers, where 20 MHz edges can ring
 * badly enough that the panel never sees a clean command. */
#define SLOW_HZ       (2 * 1000 * 1000)

/* Pixels go out a band of rows at a time: a whole 240 x 320 frame is 150 KB and
 * the board has about 86 KB free.  Sized for the widest panel handled (320 px)
 * at the widest pixel (3 bytes, the ILI9488 over SPI). */
#define BAND_LINES    16
#define MAX_W         320
#define BAND_BYTES    (MAX_W * BAND_LINES * 3)

typedef enum { CHIP_UNKNOWN, CHIP_ILI9341, CHIP_ILI9488, CHIP_ST7789 } chip_t;

static const char *const CHIP_NAMES[] = { "unknown", "ILI9341", "ILI9488", "ST7789" };

static bool                s_bus;
static spi_device_handle_t s_dev;
static uint32_t            s_dev_hz;
static chip_t              s_chip = CHIP_UNKNOWN;

/* ------------------------------------------------------------------ bus */

static esp_err_t bus_up(void)
{
    if (s_bus) {
        return ESP_OK;
    }
    gpio_config_t out = {
        .pin_bit_mask = (1ULL << PIN_DC) | (1ULL << PIN_RST) | (1ULL << PIN_TOUCH_CS),
        .mode         = GPIO_MODE_OUTPUT,
    };
    gpio_config(&out);
    /* The touch controller drives MISO whenever its CS is low; with the pin left
     * floating it can talk over the panel and every ID read comes back garbage. */
    gpio_set_level(PIN_TOUCH_CS, 1);
    gpio_set_level(PIN_RST, 1);

    spi_bus_config_t bus = {
        .mosi_io_num     = PIN_MOSI,
        .miso_io_num     = PIN_MISO,
        .sclk_io_num     = PIN_SCLK,
        .quadwp_io_num   = -1,
        .quadhd_io_num   = -1,
        .max_transfer_sz = BAND_BYTES,
    };
    esp_err_t err = spi_bus_initialize(TFT_HOST, &bus, SPI_DMA_CH_AUTO);
    if (err == ESP_OK) {
        s_bus = true;
    }
    return err;
}

/* SPI mode 0 suits the ILI9341 and most ST7789 boards that bring out CS; some
 * ST7789 batches only take mode 3, and a panel on the wrong mode ignores every
 * command and just stays white.  TFT TEST MODE3 switches it. */
static uint8_t s_mode;

/* One device on the bus at a time, re-added when the clock or mode changes. */
static esp_err_t use_clock(uint32_t hz)
{
    static uint8_t dev_mode;
    if (s_dev && s_dev_hz == hz && dev_mode == s_mode) {
        return ESP_OK;
    }
    if (s_dev) {
        spi_bus_remove_device(s_dev);
        s_dev = NULL;
    }
    dev_mode = s_mode;
    spi_device_interface_config_t dev = {
        .clock_speed_hz = (int)hz,
        .mode           = s_mode,
        .spics_io_num   = PIN_CS,
        .queue_size     = 1,
    };
    esp_err_t err = spi_bus_add_device(TFT_HOST, &dev, &s_dev);
    s_dev_hz = (err == ESP_OK) ? hz : 0;
    return err;
}

/* DC low for a command byte, high for its parameters and for pixels.  keep:
 * leave CS low afterwards, so a command and what follows stay one transfer
 * (the bus must be acquired for that). */
static void xfer(bool data, const void *buf, size_t len, bool keep)
{
    gpio_set_level(PIN_DC, data ? 1 : 0);
    spi_transaction_t t = {
        .length    = len * 8,
        .tx_buffer = buf,
        .flags     = keep ? SPI_TRANS_CS_KEEP_ACTIVE : 0,
    };
    spi_device_polling_transmit(s_dev, &t);
}

static void command(uint8_t c, const uint8_t *params, size_t n)
{
    spi_device_acquire_bus(s_dev, portMAX_DELAY);
    xfer(false, &c, 1, n > 0);
    if (n) {
        xfer(true, params, n, false);
    }
    spi_device_release_bus(s_dev);
}

/* Command byte, then up to 4 bytes clocked back in, CS held low throughout --
 * these controllers forget the command if CS rises before the read. */
static void read_reg(uint8_t c, uint8_t *out, size_t n)
{
    spi_device_acquire_bus(s_dev, portMAX_DELAY);
    xfer(false, &c, 1, true);
    gpio_set_level(PIN_DC, 1);
    spi_transaction_t t = {
        .length   = n * 8,
        .rxlength = n * 8,
        .flags    = SPI_TRANS_USE_TXDATA | SPI_TRANS_USE_RXDATA,
    };
    spi_device_polling_transmit(s_dev, &t);
    spi_device_release_bus(s_dev);
    memcpy(out, t.rx_data, n);
}

static void hard_reset(void)
{
    gpio_set_level(PIN_RST, 0);
    vTaskDelay(pdMS_TO_TICKS(20));
    gpio_set_level(PIN_RST, 1);
    vTaskDelay(pdMS_TO_TICKS(150));
}

/* ------------------------------------------------------------------ ID */

static bool all_same(const uint8_t *b, size_t n, uint8_t v)
{
    for (size_t i = 0; i < n; i++) {
        if (b[i] != v) {
            return false;
        }
    }
    return true;
}

/* Three ways in, because the controllers disagree on which works over SPI:
 *   D3 (read ID4)            ILI9341 / ILI9488: dummy, 00, 93 41 or 94 88
 *   D9 10+i, then D3         the ILI9341's SPI back door into the same bytes
 *   04 (read display ID)     ST7789: 85 85 52, often one bit late
 * All are printed raw, so a panel this does not recognise can still be named. */
static chip_t identify(void)
{
    uint8_t d3[4], id04[4], back[3];
    hard_reset();
    read_reg(0xD3, d3, 4);
    for (int i = 0; i < 3; i++) {
        uint8_t idx = (uint8_t)(0x11 + i);
        command(0xD9, &idx, 1);
        read_reg(0xD3, &back[i], 1);
    }
    read_reg(0x04, id04, 4);

    printf("TFT raw D3 %02X %02X %02X %02X  D9/D3 %02X %02X %02X  04 %02X %02X %02X %02X\n",
           d3[0], d3[1], d3[2], d3[3], back[0], back[1], back[2],
           id04[0], id04[1], id04[2], id04[3]);

    uint32_t w04 = ((uint32_t)id04[0] << 24) | ((uint32_t)id04[1] << 16) |
                   ((uint32_t)id04[2] << 8) | id04[3];
    chip_t chip = CHIP_UNKNOWN;
    if ((d3[2] == 0x93 && d3[3] == 0x41) || (back[1] == 0x93 && back[2] == 0x41)) {
        chip = CHIP_ILI9341;
    } else if ((d3[2] == 0x94 && d3[3] == 0x88) || (back[1] == 0x94 && back[2] == 0x88)) {
        chip = CHIP_ILI9488;
    } else if ((w04 >> 8) == 0x858552 || ((w04 << 1) >> 8) == 0x858552 ||
               (w04 & 0xFFFFFF) == 0x858552) {
        chip = CHIP_ST7789;
    }

    if (chip != CHIP_UNKNOWN) {
        printf("TFT id %s\n", CHIP_NAMES[chip]);
    } else if (all_same(d3, 4, 0x00) && all_same(id04, 4, 0x00)) {
        printf("TFT id unknown: every read is 00 -- MISO (SDO -> D23) not connected, "
               "or this panel does not drive SDO\n");
    } else if (all_same(d3, 4, 0xFF) && all_same(id04, 4, 0xFF)) {
        printf("TFT id unknown: every read is FF -- MISO is pulled high by something; "
               "check T_DO and the touch CS (D32)\n");
    } else {
        printf("TFT id unknown: send the raw line above\n");
    }
    return chip;
}

/* ------------------------------------------------------------------ draw */

typedef struct {
    int     w, h;
    uint8_t madctl, colmod;
    bool    invert;
    int     bpp;                     /* bytes per pixel on the wire */
    bool    tune;                    /* send the ST7789 voltage and gamma set */
} panel_t;

static panel_t panel_for(chip_t chip)
{
    switch (chip) {
    case CHIP_ST7789:
        /* Most ST7789 panels need inversion on; this project's 2.8" board does
         * not.  With it on, the 30 Nov test photo showed every bar as its
         * complement (red as cyan, white as black) in the right places. */
        return (panel_t){ 240, 320, 0x00, 0x55, false, 2, true };
    case CHIP_ILI9488:
        /* 16-bit colour is not available over SPI on this one */
        return (panel_t){ 320, 480, 0x48, 0x66, false, 3, false };
    case CHIP_ILI9341:
    default:
        /* MX | BGR: portrait, the orientation and colour order of the common
         * red 2.4" / 2.8" boards */
        return (panel_t){ 240, 320, 0x48, 0x55, false, 2, false };
    }
}

/* Quarter turns, as memory-access-control bits.  Rotation 0 is portrait with
 * the pin header at the bottom on this project's ST7789; odd rotations are
 * landscape and swap width and height.  The colour-order bit is chip specific,
 * so each chip carries its own table. */
static void rotate(panel_t *p, chip_t chip, int rot)
{
    static const uint8_t ST7789_ROT[4]  = { 0x00, 0x60, 0xC0, 0xA0 };
    static const uint8_t ILI_ROT[4]     = { 0x48, 0x28, 0x88, 0xE8 };
    rot &= 3;
    p->madctl = (chip == CHIP_ST7789) ? ST7789_ROT[rot] : ILI_ROT[rot];
    if (rot & 1) {
        int t = p->w;
        p->w = p->h;
        p->h = t;
    }
}

/* The ST7789's power-on voltages and gamma are a starting point, not a tuning:
 * with them, the menu's near-black navy (#0E1B2C) came out as a bright blue on
 * the 30 Nov photo while the full-scale test bars looked right -- the low end of
 * the curve was lifted.  These are the panel-maker values most 2.4"-2.8" ST7789
 * modules ship with (porch, gate voltages, VCOM, power, then the positive and
 * negative gamma tables).  TFT GAMMA OFF goes back to the chip's own defaults so
 * the two can be compared on the same screen. */
static bool s_gamma = true;

static void st7789_tune(void)
{
    static const struct { uint8_t cmd, len, data[14]; } SEQ[] = {
        { 0xB2, 5,  { 0x0C, 0x0C, 0x00, 0x33, 0x33 } },          /* porch */
        { 0xB7, 1,  { 0x35 } },                                  /* gate VGH/VGL */
        { 0xBB, 1,  { 0x19 } },                                  /* VCOM */
        { 0xC0, 1,  { 0x2C } },                                  /* LCM control */
        { 0xC2, 1,  { 0x01 } },                                  /* VDV/VRH from command */
        { 0xC3, 1,  { 0x12 } },                                  /* VRH */
        { 0xC4, 1,  { 0x20 } },                                  /* VDV */
        { 0xC6, 1,  { 0x0F } },                                  /* 60 Hz frame rate */
        { 0xD0, 2,  { 0xA4, 0xA1 } },                            /* power: AVDD AVCL VDS */
        { 0xE0, 14, { 0xD0, 0x04, 0x0D, 0x11, 0x13, 0x2B, 0x3F,
                      0x54, 0x4C, 0x18, 0x0D, 0x0B, 0x1F, 0x23 } }, /* positive gamma */
        { 0xE1, 14, { 0xD0, 0x04, 0x0C, 0x11, 0x13, 0x2C, 0x3F,
                      0x44, 0x51, 0x2F, 0x1F, 0x1F, 0x20, 0x23 } }, /* negative gamma */
    };
    for (size_t i = 0; i < sizeof(SEQ) / sizeof(SEQ[0]); i++) {
        command(SEQ[i].cmd, SEQ[i].data, SEQ[i].len);
    }
}

static void bring_up(const panel_t *p)
{
    hard_reset();
    command(0x01, NULL, 0);                         /* software reset */
    vTaskDelay(pdMS_TO_TICKS(150));
    command(0x11, NULL, 0);                         /* sleep out */
    vTaskDelay(pdMS_TO_TICKS(120));
    if (p->tune && s_gamma) {
        st7789_tune();
    }
    command(0x3A, &p->colmod, 1);                   /* pixel format */
    command(0x36, &p->madctl, 1);                   /* orientation, RGB/BGR */
    command(p->invert ? 0x21 : 0x20, NULL, 0);      /* inversion on / off */
    command(0x29, NULL, 0);                         /* display on */
    vTaskDelay(pdMS_TO_TICKS(20));
}

/* red green blue white black yellow cyan magenta, left to right */
static const uint8_t BARS[8][3] = {
    { 255, 0, 0 }, { 0, 255, 0 }, { 0, 0, 255 }, { 255, 255, 255 },
    { 0, 0, 0 }, { 255, 255, 0 }, { 0, 255, 255 }, { 255, 0, 255 },
};

static size_t put_pixel(uint8_t *at, const uint8_t rgb[3], int bpp)
{
    if (bpp == 3) {
        at[0] = rgb[0];
        at[1] = rgb[1];
        at[2] = rgb[2];
        return 3;
    }
    uint16_t v = (uint16_t)(((rgb[0] & 0xF8) << 8) | ((rgb[1] & 0xFC) << 3) | (rgb[2] >> 3));
    at[0] = (uint8_t)(v >> 8);                      /* the panel wants the high byte first */
    at[1] = (uint8_t)v;
    return 2;
}

/* Eight vertical bars under a black strip, with a white square in the top-left
 * corner of the strip: the corner it lands in is the panel's origin. */
static esp_err_t draw_bars(const panel_t *p)
{
    uint8_t *band = heap_caps_malloc(BAND_BYTES, MALLOC_CAP_DMA);
    if (!band) {
        return ESP_ERR_NO_MEM;
    }
    const int strip = 32, mark = 24;
    static const uint8_t WHITE[3] = { 255, 255, 255 }, BLACK[3] = { 0, 0, 0 };

    uint8_t win[4];
    spi_device_acquire_bus(s_dev, portMAX_DELAY);
    uint8_t c = 0x2A;
    win[0] = 0; win[1] = 0; win[2] = (uint8_t)((p->w - 1) >> 8); win[3] = (uint8_t)(p->w - 1);
    xfer(false, &c, 1, true);
    xfer(true, win, 4, false);
    c = 0x2B;
    win[2] = (uint8_t)((p->h - 1) >> 8); win[3] = (uint8_t)(p->h - 1);
    xfer(false, &c, 1, true);
    xfer(true, win, 4, false);
    c = 0x2C;                                       /* memory write: pixels follow */
    xfer(false, &c, 1, true);

    for (int y0 = 0; y0 < p->h; y0 += BAND_LINES) {
        int rows = (p->h - y0 < BAND_LINES) ? p->h - y0 : BAND_LINES;
        size_t n = 0;
        for (int y = y0; y < y0 + rows; y++) {
            for (int x = 0; x < p->w; x++) {
                const uint8_t *rgb;
                if (y < strip) {
                    rgb = (x < mark && y < mark) ? WHITE : BLACK;
                } else {
                    rgb = BARS[x * 8 / p->w];
                }
                n += put_pixel(band + n, rgb, p->bpp);
            }
        }
        bool last = (y0 + rows >= p->h);
        xfer(true, band, n, !last);
    }
    spi_device_release_bus(s_dev);
    heap_caps_free(band);
    return ESP_OK;
}

/* ------------------------------------------------------------------ console */

/* ------------------------------------------------------------------ for the menu */

/* The menu task and the console both drive the panel; one holds it at a time. */
static SemaphoreHandle_t s_lock;
/* The rotation the panel was last brought up for, -1 when a console command has
 * reset it or set it up differently, so the next frame starts from scratch. */
static int               s_ready_rot = -1;
static int               s_ready_w, s_ready_h;
/* TFT TEST and TFT PIN leave something on the panel or the pins that the menu
 * would otherwise paint over within 150 ms; the menu stays off until TFT UI. */
static volatile bool     s_held;

void tft_init(void)
{
    if (s_lock == NULL) {
        s_lock = xSemaphoreCreateMutex();
    }
}

bool tft_lock(TickType_t wait)
{
    return s_lock && xSemaphoreTake(s_lock, wait) == pdTRUE;
}

void tft_unlock(void)
{
    xSemaphoreGive(s_lock);
}

bool tft_held(void)
{
    return s_held;
}

bool tft_prepare(int rot, int *w, int *h)
{
    bool fresh = false;
    if (s_ready_rot != rot) {
        if (bus_up() != ESP_OK) {
            return false;
        }
        s_mode = 0;
        use_clock(WRITE_HZ);
        panel_t p = panel_for(CHIP_ST7789);
        rotate(&p, CHIP_ST7789, rot);
        bring_up(&p);
        s_ready_rot = rot;
        s_ready_w = p.w;
        s_ready_h = p.h;
        fresh = true;
    }
    *w = s_ready_w;
    *h = s_ready_h;
    return fresh;
}

void tft_frame_begin(void)
{
    uint8_t win[4] = { 0, 0, (uint8_t)((s_ready_w - 1) >> 8), (uint8_t)(s_ready_w - 1) };
    uint8_t c;
    spi_device_acquire_bus(s_dev, portMAX_DELAY);
    c = 0x2A;
    xfer(false, &c, 1, true);
    xfer(true, win, 4, false);
    win[2] = (uint8_t)((s_ready_h - 1) >> 8);
    win[3] = (uint8_t)(s_ready_h - 1);
    c = 0x2B;
    xfer(false, &c, 1, true);
    xfer(true, win, 4, false);
    c = 0x2C;
    xfer(false, &c, 1, true);
}

/* Interrupt-driven rather than polled: a full frame is 150 KB, some 60 ms on
 * the wire, and the task should sleep through that instead of spinning on a
 * core the Bluetooth stack shares. */
void tft_frame_write(const void *buf, size_t len, bool last)
{
    gpio_set_level(PIN_DC, 1);
    spi_transaction_t t = {
        .length    = len * 8,
        .tx_buffer = buf,
        .flags     = last ? 0 : SPI_TRANS_CS_KEEP_ACTIVE,
    };
    spi_device_transmit(s_dev, &t);
    if (last) {
        spi_device_release_bus(s_dev);
    }
}

/* ------------------------------------------------------------------ touch */

/* The XPT2046 sits on the same bus as the panel: its T_CLK, T_DIN and T_DO
 * join SCK (D14), SDI (D13) and SDO (D23), and only T_CS (D32) is its own.  It
 * takes at most 2.5 MHz, so it is a second device on the bus at 2 MHz, mode 0.
 * T_IRQ (D34) is not used: GPIO34 has no pull-up and the module may have none
 * either, so a press is found from the pressure reading instead. */
#define TOUCH_HZ      (2 * 1000 * 1000)
#define TOUCH_Z_MIN   400              /* pressure below this is no press */

static spi_device_handle_t s_touch;

static esp_err_t touch_dev(void)
{
    if (s_touch) {
        return ESP_OK;
    }
    spi_device_interface_config_t dev = {
        .clock_speed_hz = TOUCH_HZ,
        .mode           = 0,
        .spics_io_num   = PIN_TOUCH_CS,
        .queue_size     = 1,
    };
    return spi_bus_add_device(TFT_HOST, &dev, &s_touch);
}

/* One conversion: the command byte, then 12 bits back, MSB first, starting one
 * clock after the command. */
static int xpt(uint8_t cmd)
{
    spi_transaction_t t = {
        .length   = 24,
        .rxlength = 24,
        .flags    = SPI_TRANS_USE_TXDATA | SPI_TRANS_USE_RXDATA,
        .tx_data  = { cmd, 0, 0 },
    };
    spi_device_polling_transmit(s_touch, &t);
    return (((t.rx_data[1] << 8) | t.rx_data[2]) >> 3) & 0xFFF;
}

static int median5(int *v)
{
    for (int i = 1; i < 5; i++) {
        for (int j = i; j > 0 && v[j - 1] > v[j]; j--) {
            int t = v[j];
            v[j] = v[j - 1];
            v[j - 1] = t;
        }
    }
    return v[2];
}

bool tft_touch_read(tft_touch_t *t)
{
    memset(t, 0, sizeof(*t));
    if (bus_up() != ESP_OK || touch_dev() != ESP_OK) {
        return false;
    }
    int xs[5], ys[5];
    spi_device_acquire_bus(s_touch, portMAX_DELAY);
    /* ...1 keeps the ADC powered between conversions; the last command, ...0,
       powers it down again and re-arms the pen interrupt */
    t->z1 = xpt(0xB1);
    t->z2 = xpt(0xC1);
    for (int i = 0; i < 5; i++) {
        xs[i] = xpt(0xD1);
        ys[i] = xpt(0x91);
    }
    xpt(0xD0);
    spi_device_release_bus(s_touch);

    /* the median of five throws away the odd sample taken as a finger lands or
       lifts, which is where resistive panels jump */
    t->x = median5(xs);
    t->y = median5(ys);
    /* Untouched, Z1 reads near 0 and Z2 near full scale.  A line that is not
       connected reads all 0 or all 1, which these limits also turn away. */
    int z = t->z1 + 4095 - t->z2;
    t->pressed = t->z1 > 50 && t->z1 < 4000 && t->z2 > t->z1 && z > TOUCH_Z_MIN &&
                 t->x > 100 && t->x < 4000 && t->y > 100 && t->y < 4000;
    return true;
}

/* ------------------------------------------------------------------ wiring check */

/* TFT PIN <name>: one signal held at 3.3 V and the other four at 0 V, static,
 * so each wire can be checked with a multimeter at the panel's own header.
 * A panel that stays white through every speed and SPI mode is almost always
 * a wire that does not reach the pin it should, and this finds which. */
static const struct { const char *name; gpio_num_t pin; } SIGNALS[] = {
    { "CS",  PIN_CS   },
    { "DC",  PIN_DC   },
    { "RST", PIN_RST  },
    { "SDI", PIN_MOSI },
    { "SCK", PIN_SCLK },
};
#define N_SIGNALS (sizeof(SIGNALS) / sizeof(SIGNALS[0]))

/* The SPI driver owns SCK, SDI and CS while the bus is up; hand them back so
 * they can be driven as plain outputs.  The next TFT TEST brings the bus up
 * again from scratch. */
static void pins_as_gpio(void)
{
    if (s_touch) {
        spi_bus_remove_device(s_touch);
        s_touch = NULL;
    }
    if (s_dev) {
        spi_bus_remove_device(s_dev);
        s_dev = NULL;
        s_dev_hz = 0;
    }
    if (s_bus) {
        spi_bus_free(TFT_HOST);
        s_bus = false;
    }
    for (size_t i = 0; i < N_SIGNALS; i++) {
        gpio_reset_pin(SIGNALS[i].pin);
        gpio_set_direction(SIGNALS[i].pin, GPIO_MODE_OUTPUT);
        gpio_set_level(SIGNALS[i].pin, 0);
    }
}

static void pin_check(const char *which)
{
    pins_as_gpio();
    for (size_t i = 0; i < N_SIGNALS; i++) {
        if (strncasecmp(which, SIGNALS[i].name, strlen(SIGNALS[i].name)) == 0) {
            gpio_set_level(SIGNALS[i].pin, 1);
            printf("TFT pin %s (GPIO%d) now 3.3 V, the other four 0 V -- measure the screen's "
                   "%s pin against its GND\n", SIGNALS[i].name, (int)SIGNALS[i].pin,
                   SIGNALS[i].name);
            return;
        }
    }
    printf("TFT all five signals now 0 V.  TFT PIN CS|DC|RST|SDI|SCK sets one to 3.3 V\n");
}

/* Case-insensitive "does this option appear anywhere in the line". */
static bool has_opt(const char *s, const char *opt)
{
    size_t n = strlen(opt);
    for (; *s; s++) {
        if (strncasecmp(s, opt, n) == 0) {
            return true;
        }
    }
    return false;
}

/* The panel on this project is a 2.8" ST7789 with XPT2046 touch, so that is
 * what a test draws for when the ID cannot be read (MISO loose, or a panel that
 * does not drive SDO).  A chip named on the line overrides both. */
static chip_t chip_to_draw(const char *arg, chip_t read)
{
    if (has_opt(arg, "ILI9341")) return CHIP_ILI9341;
    if (has_opt(arg, "ILI9488")) return CHIP_ILI9488;
    if (has_opt(arg, "ST7789"))  return CHIP_ST7789;
    return read != CHIP_UNKNOWN ? read : CHIP_ST7789;
}

/* lock held */
static void run_command(const char *arg)
{
    if (strncasecmp(arg, "PIN", 3) == 0) {
        const char *which = arg + 3;
        while (*which == ' ') {
            which++;
        }
        s_held = true;
        s_ready_rot = -1;
        pin_check(which);
        return;
    }

    if (strncasecmp(arg, "GAMMA", 5) == 0) {
        if (has_opt(arg + 5, "OFF")) {
            s_gamma = false;
        } else if (has_opt(arg + 5, "ON")) {
            s_gamma = true;
        }
        s_held = false;
        s_ready_rot = -1;               /* the menu brings the panel up again with it */
        printf("TFT gamma %s -- the menu redraws with the ST7789 %s.  TFT GAMMA ON|OFF\n",
               s_gamma ? "on" : "off",
               s_gamma ? "voltage and gamma set" : "power-on defaults");
        return;
    }

    if (strncasecmp(arg, "UI", 2) == 0) {
        s_held = false;
        s_ready_rot = -1;               /* the panel may have been left set up for a test */
        printf("TFT menu back on the screen\n");
        return;
    }

    esp_err_t err = bus_up();
    if (err != ESP_OK) {
        printf("TFT bus failed: %s\n", esp_err_to_name(err));
        return;
    }

    if (strncasecmp(arg, "ID", 2) == 0) {
        s_mode = has_opt(arg, "MODE3") ? 3 : 0;
        use_clock(READ_HZ);
        s_chip = identify();
        s_ready_rot = -1;               /* reading the ID resets the panel */

    } else if (strncasecmp(arg, "TEST", 4) == 0) {
        s_held = true;
        s_ready_rot = -1;
        bool slow = has_opt(arg, "SLOW");
        s_mode = has_opt(arg, "MODE3") ? 3 : 0;
        use_clock(READ_HZ);
        s_chip = identify();
        chip_t chip = chip_to_draw(arg, s_chip);
        panel_t p = panel_for(chip);
        int rot = has_opt(arg, "ROT1") ? 1 : has_opt(arg, "ROT2") ? 2 : has_opt(arg, "ROT3") ? 3 : 0;
        rotate(&p, chip, rot);
        if (has_opt(arg, "INV")) {
            p.invert = !p.invert;               /* the other inversion from the default */
        }
        use_clock(slow ? SLOW_HZ : WRITE_HZ);
        bring_up(&p);
        err = draw_bars(&p);
        if (err != ESP_OK) {
            printf("TFT draw failed: %s\n", esp_err_to_name(err));
        } else {
            printf("TFT bars drawn %dx%d as %s, rotation %d, inversion %s, SPI mode %u at %u MHz: "
                   "expect red green blue white black yellow cyan magenta from the left, "
                   "white square top-left.  TFT UI brings the menu back\n",
                   p.w, p.h, CHIP_NAMES[chip], rot, p.invert ? "on" : "off",
                   (unsigned)s_mode, (unsigned)(s_dev_hz / 1000000));
        }

    } else if (strncasecmp(arg, "TOUCH", 5) == 0) {
        const char *sub = arg + 5;
        if (has_opt(sub, "CAL")) {
            tft_ui_calibrate();
            printf("TFT touch calibration on the screen: tap the centre of each of the three crosses\n");
        } else if (has_opt(sub, "LOG")) {
            bool on = !has_opt(sub, "OFF");
            tft_ui_touch_log(on);
            printf("TFT touch log %s\n", on ? "on: a line for every press and release" : "off");
        } else {
            tft_touch_t t;
            if (!tft_touch_read(&t)) {
                printf("TFT touch: bus failed\n");
                return;
            }
            printf("TFT touch raw x=%d y=%d z1=%d z2=%d pressed=%d\n",
                   t.x, t.y, t.z1, t.z2, t.pressed ? 1 : 0);
            if (t.z1 == 0 && t.z2 == 0 && t.x == 0 && t.y == 0) {
                printf("TFT touch: every reading 0 -- T_DO not on D23, or T_CLK / T_DIN not on "
                       "D14 / D13, or T_CS not on D32\n");
            } else if (t.z1 == 4095 && t.z2 == 4095) {
                printf("TFT touch: every reading 4095 -- T_DO (D23) held high; check T_CS on D32\n");
            }
        }

    } else {
        printf("TFT commands: TFT UI | TFT GAMMA ON|OFF | TFT TOUCH [RAW|CAL|LOG ON|OFF] | TFT ID [MODE3] | TFT TEST [ROT0..3] [INV] [SLOW] [MODE3] "
               "[ST7789|ILI9341|ILI9488] | TFT PIN CS|DC|RST|SDI|SCK|OFF\n");
    }
}

bool tft_handle_command(const char *line)
{
    if (strncasecmp(line, "TFT", 3) != 0) {
        return false;
    }
    const char *arg = line + 3;
    while (*arg == ' ') {
        arg++;
    }
    /* a menu frame takes ~70 ms; wait that out rather than corrupt it */
    if (!tft_lock(pdMS_TO_TICKS(1000))) {
        printf("TFT busy\n");
        return true;
    }
    run_command(arg);
    tft_unlock();
    tft_ui_poke();
    return true;
}
