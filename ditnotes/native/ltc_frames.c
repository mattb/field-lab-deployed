// Let libltc own the platform-specific bit fields. Expose only sample positions
// and decoded clock values to Python. Input is one 48 kHz mono window.
#include <ltc.h>
#include <stdint.h>

int field_lab_frames(float *samples, size_t length, int samples_per_frame,
                     int32_t (*rows)[4], int capacity) {
    LTCDecoder *decoder = ltc_decoder_create(samples_per_frame, capacity + 1);
    if (!decoder) return -1;
    ltc_decoder_write_float(decoder, samples, length, 0);
    LTCFrameExt frame;
    int count = 0;
    while (count < capacity && ltc_decoder_read(decoder, &frame)) {
        if (frame.reverse) continue;
        SMPTETimecode tc;
        ltc_frame_to_time(&tc, &frame.ltc, 0);
        if (tc.hours >= 24 || tc.mins >= 60 || tc.secs >= 60 || tc.frame >= 30) continue;
        rows[count][0] = frame.off_start;
        rows[count][1] = tc.hours * 3600 + tc.mins * 60 + tc.secs;
        rows[count][2] = tc.frame;
        rows[count][3] = frame.ltc.dfbit;
        count++;
    }
    ltc_decoder_free(decoder);
    return count;
}
