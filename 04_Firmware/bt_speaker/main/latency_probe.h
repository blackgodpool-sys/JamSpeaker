/*
 * latency_probe.h -- instrumentation for measuring this speaker's audio latency
 *
 * The speaker itself is the most accurate instrument available: it knows, to
 * the sample, when audio arrives from the A2DP stack and when it is handed to
 * the I2S DMA.  No microphone is involved, so nothing has to be calibrated out.
 *
 * The probe watches the PCM stream for a loud transient (a "click" played by
 * the host) and timestamps that same transient at two points in the pipeline:
 *
 *     A2DP decode --> [ringbuffer] --> i2s_channel_write --> [DMA] --> DAC
 *                  ^                ^                                ^
 *                 AIN              AOUT                    AOUT + dma_ms
 *
 * The host syncs its clock to esp_timer over the serial link (PING/PONG), so
 * it can express all of this on its own timeline and compute true end-to-end
 * latency from "the browser scheduled the click" to "the sample reached the DAC".
 *
 * Hook it up with four calls; see latency_probe_init() for the wiring.
 */

#ifndef LATENCY_PROBE_H
#define LATENCY_PROBE_H

#include <stdint.h>
#include <stddef.h>
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Start the console task and record the pipeline geometry needed to convert
 * buffered bytes into milliseconds.  Call once from app_main, after the
 * ringbuffer exists and I2S has been configured. */
void latency_probe_init(RingbufHandle_t rb, size_t rb_capacity,
                        int dma_desc_num, int dma_frame_num, uint32_t sample_rate);

/* Call whenever the I2S clock is reconfigured, so byte->ms stays correct. */
void latency_probe_set_rate(uint32_t sample_rate);

/* Call from the A2DP data callback with the freshly decoded PCM.
 * Runs in the Bluetooth task: scanning is O(n) over a few hundred bytes and
 * nothing here blocks or prints. */
void latency_probe_on_a2dp_in(const uint8_t *pcm, uint32_t len);

/* Call from the I2S writer task with the chunk about to be written, BEFORE any
 * volume scaling, so both detection points see the same amplitude scale. */
void latency_probe_on_i2s_write(const uint8_t *pcm, size_t len);

#ifdef __cplusplus
}
#endif

#endif /* LATENCY_PROBE_H */
