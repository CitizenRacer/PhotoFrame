// Exercise the actual flash rotation algorithm using an in-memory partition.
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdlib.h>
#include "firmware/main/cache.h"
#include "firmware/main/wifi_profile.h"
#include "firmware/main/rotation.h"

static uint8_t flash[SLOTS*STRIDE], pixels[FRAME_BYTES];
static bool fail_metadata;
static bool load_bytes(size_t off, void *dst, size_t n) {
    assert(off+n <= sizeof flash);
    memcpy(dst, flash+off, n);
    return true;
}
static bool save_bytes(size_t off, const void *src, size_t n) {
    if (fail_metadata && n == sizeof(record)) return false;
    assert(off+n <= sizeof flash);
    memcpy(flash+off, src, n);
    return true;
}
static bool wipe_slot(size_t off) {
    memset(flash+off, 0xff, STRIDE);
    return true;
}

int main(void) {
    // Test exact byte limits and preserve punctuation in phone-submitted fields.
    wifi_profile profile;
    char form[] = "1\nCafe + &\nA+b & %!";
    assert(parse_profile(form,sizeof form-1,&profile));
    assert(!strcmp(profile.ssid,"Cafe + &") && !strcmp(profile.password,"A+b & %!"));
    char full[98];
    memset(full,'x',sizeof full);
    full[0]='0'; full[1]=full[34]='\n';
    assert(parse_profile(full,sizeof full,&profile));
    assert(!parse_profile(full,sizeof full+1,&profile));
    assert(!parse_profile(full,42,&profile));
    full[0]='2';
    assert(!parse_profile(full,sizeof full,&profile));
    full[0]='1'; full[40]=0;
    assert(!parse_profile(full,sizeof full,&profile));
    cursor current = {0};
    scan_cache();
    assert(!fallback(pixels, &current));
    uint32_t black = frame_crc(pixels);
    assert(remember(pixels, black) == 0);
    current = (cursor){0, black, true};
    assert(!fallback(pixels, &current));
    memset(pixels, 0x11, FRAME_BYTES);
    assert(remember(pixels, frame_crc(pixels)) == 1);
    scan_cache();
    assert(fallback(pixels, &current) && pixels[0] == 0x11);
    assert(fallback(pixels, &current) && pixels[0] == 0);
    flash[STRIDE+sizeof(record)] ^= 1;
    assert(!fallback(pixels, &current));
    fail_metadata = true;
    memset(pixels, 0x33, FRAME_BYTES);
    assert(remember(pixels, frame_crc(pixels)) == SLOTS);
    scan_cache();
    assert(!fallback(pixels, &current));
    fail_metadata = false;
    for (unsigned i=0; i<15; ++i) {
        pixels[0] = (i/4)*16 + i%4;
        assert(remember(pixels, frame_crc(pixels)) < SLOTS);
    }
    scan_cache();
    assert(fallback(pixels, &current));

    // Check the timer on Friday at 17:00 across spring and fall time changes.
    setenv("TZ","PST8PDT,M3.2.0/2,M11.1.0/2",1);
    tzset();
    for (int i=0; i<2; ++i) {
        struct tm fri = {.tm_year=127,.tm_mon=i?10:2,.tm_mday=i?5:12,.tm_hour=17,.tm_isdst=-1};
        time_t t = mktime(&fri);
        assert(next_wake(t)-t == (i?65:63)*3600);
        assert(next_wake(t-1799)==t);
    }
}
