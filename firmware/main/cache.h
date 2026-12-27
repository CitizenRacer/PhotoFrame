#pragma once
#include "receiver.h"

// 12 erase-aligned slots on the 16 MB board. Write metadata last so a power
// failure never makes a partial download look like a committed photograph.
#define SLOTS 12u
#define STRIDE 0xf0000u
#define MARK 0x31434650u
typedef struct { uint32_t magic, sequence, crc, inverse; } record;
typedef struct { unsigned slot; uint32_t crc; bool valid; } cursor;
static record entries[SLOTS];
static unsigned oldest;
static uint32_t sequence;

// Isolate ESP flash calls behind a small interface for host fault-injection tests.
static bool load_bytes(size_t offset, void *dst, size_t n);
static bool save_bytes(size_t offset, const void *src, size_t n);
static bool wipe_slot(size_t offset);

static void scan_cache(void) {
    sequence = oldest = 0;
    for (unsigned i=0; i<SLOTS; ++i) {
        record *r = &entries[i];
        if (!load_bytes(i*STRIDE, r, sizeof *r) || r->magic != MARK ||
            r->inverse != ~(r->crc ^ r->sequence)) {
            r->magic = 0;
        } else if (r->sequence > sequence) {
            sequence = r->sequence;
            oldest = (i+1)%SLOTS;
        }
    }
}

static unsigned remember(const uint8_t *pixels, uint32_t crc) {
    // Avoid flash wear when a repeated photo is already stored.
    for (unsigned i=0; i<SLOTS; ++i)
        if (entries[i].magic == MARK && entries[i].crc == crc) return i;
    unsigned pos = oldest;
    size_t base = pos * STRIDE;
    ++sequence;
    record header = {MARK, sequence, crc, ~(crc ^ sequence)};
    entries[pos].magic = 0;
    if (!wipe_slot(base) || !save_bytes(base+sizeof header, pixels, FRAME_BYTES) ||
        !save_bytes(base, &header, sizeof header)) return SLOTS;
    entries[pos] = header;
    oldest = (pos+1)%SLOTS;
    return pos;
}

static bool fallback(uint8_t *pixels, cursor *next) {
    // Start after the last displayed slot. A single repeated image is a no-op.
    for (unsigned n=1; n<=SLOTS; ++n) {
        unsigned i = (next->slot+n)%SLOTS;
        record *r = &entries[i];
        if (r->magic != MARK || (next->valid && next->crc == r->crc)) continue;
        if (load_bytes(i*STRIDE+sizeof *r, pixels, FRAME_BYTES) &&
            frame_crc(pixels) == r->crc) {
            *next = (cursor){i, r->crc, true};
            return true;
        }
        r->magic = 0;
    }
    return false;
}
