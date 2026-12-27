#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <string.h>

#define FRAME_BYTES 960000u
typedef int (*read_fn)(void *, uint8_t *, size_t);

// A short TCP read is normal. Reject EOF or timeout before the declared length.
static inline bool read_exact(read_fn read_some, void *ctx, uint8_t *p, size_t n) {
    while (n) {
        int got = read_some(ctx, p, n > 4096 ? 4096 : n);
        if (got <= 0 || (size_t)got > n) return false;
        p += got;
        n -= got;
    }
    return true;
}

static inline uint32_t big32(const uint8_t *p) {
    return (uint32_t)p[0]<<24 | (uint32_t)p[1]<<16 | (uint32_t)p[2]<<8 | p[3];
}

// The same CRC protects both the wire payload and offline flash copies.
static inline uint32_t frame_crc(const uint8_t *buf) {
    uint32_t crc = UINT32_MAX;
    for (size_t i = 0; i < FRAME_BYTES; i++) {
        uint8_t b = buf[i];
        crc ^= b;
        for (int j = 0; j < 8; j++)
            crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0);
    }
    return ~crc;
}

// Caller owns a PSRAM staging buffer. Only refresh the panel on success.
static inline bool receive_frame(read_fn fn, void *ctx, uint8_t *buf, size_t capacity) {
    uint8_t h[12];
    if (!buf || capacity < FRAME_BYTES || !read_exact(fn, ctx, h, sizeof h) ||
        memcmp(h, "PF01", 4) || big32(h+4) != FRAME_BYTES ||
        !read_exact(fn, ctx, buf, FRAME_BYTES)) return false;
    for (size_t i=0; i<FRAME_BYTES; i++) {
        uint8_t b = buf[i];
        if (!(0x6fu & (1u << (b >> 4))) || !(0x6fu & (1u << (b & 15)))) return false;
    }
    return frame_crc(buf) == big32(h+8);
}
