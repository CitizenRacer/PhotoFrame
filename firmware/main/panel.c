// Dual-controller GDEB0709E01. Pinout and timing data from Seeed's 7.09 kit:
// https://wiki.seeedstudio.com/7inch09_epaper_kit_with_esp_idf/
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <string.h>

enum { LEFT=44, RIGHT=41, DC=10, RESET=38, ENABLE=43, BUSY=4 };
static spi_device_handle_t spi;
static void delay_ms(unsigned ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }

// Bit 0 selects the primary controller, bit 1 selects the secondary.
static void select_chip(int mask) {
    gpio_set_level(LEFT, !(mask & 1));
    gpio_set_level(RIGHT, !(mask & 2));
}

static bool transfer(const uint8_t *bytes, size_t count) {
    spi_transaction_t tx = {.length=count*8, .tx_buffer=bytes};
    return spi_device_transmit(spi, &tx) == ESP_OK;
}

// Keep command and parameters inside a single chip-select interval.
static bool command(int mask, uint8_t op, const uint8_t *args, size_t n) {
    select_chip(mask);
    gpio_set_level(DC, 0);
    bool ok = transfer(&op, 1);
    gpio_set_level(DC, 1);
    if (ok && n) ok = transfer(args, n);
    select_chip(0);
    delay_ms(10);
    return ok;
}

static bool ready(void) {
    // A full pigment refresh takes roughly 27 seconds at room temperature.
    for (int i=0; i<900; i++) {
        if (gpio_get_level(BUSY)) return true;
        delay_ms(100);
    }
    return false;
}

static bool initialize(void) {
    gpio_config_t outputs = {.mode=GPIO_MODE_OUTPUT,
        .pin_bit_mask=(1ULL<<LEFT)|(1ULL<<RIGHT)|(1ULL<<DC)|(1ULL<<RESET)|(1ULL<<ENABLE)};
    gpio_config_t input = {.mode=GPIO_MODE_INPUT, .pin_bit_mask=1ULL<<BUSY,
                           .pull_up_en=GPIO_PULLUP_ENABLE};
    spi_bus_config_t bus = {.mosi_io_num=9, .sclk_io_num=7, .miso_io_num=-1,
                            .quadwp_io_num=-1, .quadhd_io_num=-1};
    spi_device_interface_config_t dev = {.clock_speed_hz=10000000, .spics_io_num=-1,
                                         .queue_size=1};
    if (gpio_config(&outputs) || gpio_config(&input) ||
        spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO) ||
        spi_bus_add_device(SPI2_HOST, &dev, &spi)) return false;
    select_chip(0);
    gpio_set_level(ENABLE, 1);
    delay_ms(10);
    gpio_set_level(RESET, 0);
    delay_ms(20);
    gpio_set_level(RESET, 1);
    delay_ms(20);
    if (!ready()) return false;

    // Power and booster settings are primary-only. Both chips need window,
    // temperature, timing and OTP waveform settings on every cold wake.
    static const struct { uint8_t mask, op, len, data[9]; } setup[] = {
        {1,0x74,9,{0,12,12,0xd9,0xdd,0xdd,0x15,0x15,0x55}},
        {3,0xf0,6,{0x49,0x55,0x13,0x5d,5,0x10}}, {3,0,2,{0xdf,0x69}},
        {1,0xa5,3,{0x44,0x54,0}}, {3,0x50,1,{0x37}}, {3,0x60,2,{3,3}},
        {3,0x86,1,{16}}, {3,0xe3,1,{0x22}}, {3,0x61,4,{4,0xb0,3,0x20}},
        {1,1,6,{15,0,0x28,0x2c,0x28,0x38}}, {1,0xb6,1,{7}},
        {1,6,2,{0xe0,0x20}}, {1,0xb7,1,{1}}, {1,5,2,{0xe0,0x20}},
        {1,0xb0,1,{1}}, {1,0xb1,1,{2}}, {3,0xe0,1,{1}}
    };
    for (size_t i=0; i<sizeof setup/sizeof setup[0]; i++)
        if (!command(setup[i].mask, setup[i].op, setup[i].data, setup[i].len))
            return false;
    return ready();
}

static bool draw(const uint8_t *pixels) {
    if (!initialize()) return false;
    for (int side=0; side<2; side++) {
        // Hold CS across all 1600 half-rows. Bounce through internal memory
        // so SPI DMA never has to access the PSRAM framebuffer directly.
        uint8_t row[300] __attribute__((aligned(4)));
        uint8_t write_ram = 0x10;
        select_chip(1<<side);
        gpio_set_level(DC, 0);
        if (!transfer(&write_ram, 1)) return false;
        gpio_set_level(DC, 1);
        for (int y=0; y<1600; y++) {
            memcpy(row, pixels + y*600 + side*300, sizeof row);
            if (!transfer(row, sizeof row)) return false;
        }
        select_chip(0);
    }
    // Power on, refresh and power off. Never issue a follow-up while busy.
    uint8_t start=1, stop=0;
    return command(3,4,NULL,0) && ready() &&
           command(3,0x12,&start,1) && ready() &&
           command(3,2,&stop,1) && ready();
}

bool panel_show(const uint8_t *pixels) {
    bool ok = draw(pixels);
    select_chip(0);
    gpio_set_level(ENABLE, 0);
    return ok;
}
