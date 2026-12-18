idf_component_register(SRCS "main.c"
                            "audio.c"
                            "latency_probe.c"
                            "eq_dsp.c"
                            "eq.c"
                            "sep_stft.c"
                            "ui_menu.c"
                            "tft.c"
                            "tft_ui.c"
                            "font_plex.c"
                            "litejam.c"
                    PRIV_REQUIRES bt nvs_flash esp_driver_gpio esp_driver_i2s
                                  esp_driver_uart esp_driver_spi esp_timer esp_ringbuf
                    INCLUDE_DIRS ".")

target_compile_options(${COMPONENT_LIB} PRIVATE -Wno-unused-const-variable)

# The transform runs 172 times a second and has to finish inside 5.8 ms; at the
# project's default optimisation it measured 4.7 ms average and 10.5 ms worst
# case, which is over budget.  Only these two files are built for speed, so the
# rest of the firmware keeps the debug-friendly settings.
set_source_files_properties(sep_stft.c eq_dsp.c PROPERTIES
                            COMPILE_OPTIONS "-O2;-ffast-math")
