#pragma once
#include <time.h>
#include <stdbool.h>

// Pacific UTC offsets are whole hours. Walk UTC half-hours and apply local
// weekday and clock rules at each candidate, even over a DST weekend.
static bool scheduled_slot(time_t stamp) {
    struct tm local;
    localtime_r(&stamp, &local);
    int minutes = local.tm_hour * 60 + local.tm_min;
    return local.tm_wday >= 1 && local.tm_wday <= 5 &&
           minutes >= 540 && minutes <= 1020 && minutes % 30 == 0;
}

static time_t next_wake(time_t now) {
    // A clockless cold boot retries time acquisition instead of guessing a day.
    if (now < 1735689600) return now + 900;
    time_t target = now - now % 1800 + 1800;
    while (!scheduled_slot(target)) target += 1800;
    return target;
}
