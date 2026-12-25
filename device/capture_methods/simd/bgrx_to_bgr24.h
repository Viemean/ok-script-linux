#ifndef OK_BGRX_TO_BGR24_H
#define OK_BGRX_TO_BGR24_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#if defined(__x86_64__) && (defined(__GNUC__) || defined(__clang__))
#include <immintrin.h>
#define OK_BGRX_X86_SIMD 1
#endif

static void ok_bgrx_to_bgr24_scalar4(const uint8_t *src, int src_stride,
                                     uint8_t *dst, int w, int h) {
    for (int y = 0; y < h; y++) {
        const uint8_t *__restrict__ row_in = src + (size_t)y * (size_t)src_stride;
        uint8_t *__restrict__ row_out = dst + (size_t)y * (size_t)w * 3;
        int x = 0;
        for (; x + 3 < w; x += 4) {
            uint32_t p0, p1, p2, p3;
            memcpy(&p0, row_in + (size_t)x * 4 + 0, 4);
            memcpy(&p1, row_in + (size_t)x * 4 + 4, 4);
            memcpy(&p2, row_in + (size_t)x * 4 + 8, 4);
            memcpy(&p3, row_in + (size_t)x * 4 + 12, 4);
            uint32_t o0 = (p0 & 0x00FFFFFFu) | ((p1 & 0xFFu) << 24);
            uint32_t o1 = ((p1 >> 8) & 0x0000FFFFu) | ((p2 & 0xFFFFu) << 16);
            uint32_t o2 = ((p2 >> 16) & 0x000000FFu) | ((p3 & 0xFFFFFFu) << 8);
            memcpy(row_out + (size_t)x * 3 + 0, &o0, 4);
            memcpy(row_out + (size_t)x * 3 + 4, &o1, 4);
            memcpy(row_out + (size_t)x * 3 + 8, &o2, 4);
        }
        for (; x < w; x++) {
            row_out[x * 3 + 0] = row_in[x * 4 + 0];
            row_out[x * 3 + 1] = row_in[x * 4 + 1];
            row_out[x * 3 + 2] = row_in[x * 4 + 2];
        }
    }
}

#ifdef OK_BGRX_X86_SIMD
__attribute__((target("avx2")))
static void ok_bgrx_to_bgr24_avx2(const uint8_t *src, int src_stride,
                                  uint8_t *dst, int w, int h) {
    const __m256i shuf = _mm256_setr_epi8(
        0, 1, 2,  4, 5, 6,  8, 9, 10,  12, 13, 14,  -1, -1, -1, -1,
        0, 1, 2,  4, 5, 6,  8, 9, 10,  12, 13, 14,  -1, -1, -1, -1);

    for (int y = 0; y < h; y++) {
        const uint8_t *__restrict__ row_in = src + (size_t)y * (size_t)src_stride;
        uint8_t *__restrict__ row_out = dst + (size_t)y * (size_t)w * 3;
        int x = 0;
        for (; x + 15 < w; x += 16) {
            __m256i sh0 = _mm256_shuffle_epi8(
                _mm256_loadu_si256((const __m256i *)(row_in + (size_t)x * 4)), shuf);
            __m256i sh1 = _mm256_shuffle_epi8(
                _mm256_loadu_si256((const __m256i *)(row_in + (size_t)x * 4 + 32)), shuf);
            __m128i c0 = _mm256_castsi256_si128(sh0);
            __m128i c1 = _mm256_extracti128_si256(sh0, 1);
            __m128i c2 = _mm256_castsi256_si128(sh1);
            __m128i c3 = _mm256_extracti128_si256(sh1, 1);
            uint8_t *out = row_out + (size_t)x * 3;
            _mm_storeu_si128((__m128i *)(out + 0),
                             _mm_or_si128(c0, _mm_slli_si128(c1, 12)));
            _mm_storeu_si128((__m128i *)(out + 16),
                             _mm_or_si128(_mm_srli_si128(c1, 4), _mm_slli_si128(c2, 8)));
            _mm_storeu_si128((__m128i *)(out + 32),
                             _mm_or_si128(_mm_srli_si128(c2, 8), _mm_slli_si128(c3, 4)));
        }
        for (; x < w; x++) {
            row_out[x * 3 + 0] = row_in[x * 4 + 0];
            row_out[x * 3 + 1] = row_in[x * 4 + 1];
            row_out[x * 3 + 2] = row_in[x * 4 + 2];
        }
    }
}

__attribute__((target("avx512f,avx512bw,avx512vl,avx512vbmi")))
static void ok_bgrx_to_bgr24_avx512_vbmi(const uint8_t *src, int src_stride,
                                         uint8_t *dst, int w, int h) {
    /* 64 像素 (4×64B 输入) 经 VBMI 压缩为 4×48B，再拼成 3×64B 完整 cache line 写入。 */
    static const uint8_t perm64[64] = {
         0, 1, 2,   4, 5, 6,   8, 9,10,  12,13,14,
        16,17,18,  20,21,22,  24,25,26,  28,29,30,
        32,33,34,  36,37,38,  40,41,42,  44,45,46,
        48,49,50,  52,53,54,  56,57,58,  60,61,62,
         0, 0, 0,   0, 0, 0,   0, 0, 0,   0, 0, 0,  0, 0, 0, 0
    };
    const __m512i perm = _mm512_loadu_si512(perm64);
    const __m512i idx_o0_s1 = _mm512_setr_epi32(0,0,0,0,0,0,0,0,0,0,0,0, 0,1,2,3);
    const __m512i idx_o1_s1 = _mm512_setr_epi32(4,5,6,7,8,9,10,11, 0,0,0,0,0,0,0,0);
    const __m512i idx_o1_s2 = _mm512_setr_epi32(0,0,0,0,0,0,0,0, 0,1,2,3,4,5,6,7);
    const __m512i idx_o2_s2 = _mm512_setr_epi32(8,9,10,11, 0,0,0,0,0,0,0,0,0,0,0,0);
    const __m512i idx_o2_s3 = _mm512_setr_epi32(0,0,0,0, 0,1,2,3,4,5,6,7,8,9,10,11);

    for (int y = 0; y < h; y++) {
        const uint8_t *__restrict__ row_in = src + (size_t)y * (size_t)src_stride;
        uint8_t *__restrict__ row_out = dst + (size_t)y * (size_t)w * 3;
        int x = 0;
        for (; x + 63 < w; x += 64) {
            __m512i s0 = _mm512_permutexvar_epi8(
                perm, _mm512_loadu_si512((const __m512i *)(row_in + (size_t)x * 4 + 0)));
            __m512i s1 = _mm512_permutexvar_epi8(
                perm, _mm512_loadu_si512((const __m512i *)(row_in + (size_t)x * 4 + 64)));
            __m512i s2 = _mm512_permutexvar_epi8(
                perm, _mm512_loadu_si512((const __m512i *)(row_in + (size_t)x * 4 + 128)));
            __m512i s3 = _mm512_permutexvar_epi8(
                perm, _mm512_loadu_si512((const __m512i *)(row_in + (size_t)x * 4 + 192)));
            uint8_t *out = row_out + (size_t)x * 3;
            _mm512_storeu_si512(
                (__m512i *)(out + 0),
                _mm512_mask_permutexvar_epi32(s0, 0xF000, idx_o0_s1, s1));
            _mm512_storeu_si512(
                (__m512i *)(out + 64),
                _mm512_mask_permutexvar_epi32(
                    _mm512_permutexvar_epi32(idx_o1_s1, s1), 0xFF00, idx_o1_s2, s2));
            _mm512_storeu_si512(
                (__m512i *)(out + 128),
                _mm512_mask_permutexvar_epi32(
                    _mm512_permutexvar_epi32(idx_o2_s2, s2), 0xFFF0, idx_o2_s3, s3));
        }
        for (; x < w; x++) {
            row_out[x * 3 + 0] = row_in[x * 4 + 0];
            row_out[x * 3 + 1] = row_in[x * 4 + 1];
            row_out[x * 3 + 2] = row_in[x * 4 + 2];
        }
    }
}
#endif

typedef void (*ok_bgrx_fn_t)(const uint8_t *, int, uint8_t *, int, int);

static inline int ok_bgrx_has_avx512_vbmi(void) {
#ifdef OK_BGRX_X86_SIMD
    return __builtin_cpu_supports("avx512f") &&
           __builtin_cpu_supports("avx512bw") &&
           __builtin_cpu_supports("avx512vl") &&
           __builtin_cpu_supports("avx512vbmi");
#else
    return 0;
#endif
}

static inline ok_bgrx_fn_t ok_bgrx_select_kernel(void) {
#ifdef OK_BGRX_X86_SIMD
    if (ok_bgrx_has_avx512_vbmi()) {
        return ok_bgrx_to_bgr24_avx512_vbmi;
    }
    if (__builtin_cpu_supports("avx2")) {
        return ok_bgrx_to_bgr24_avx2;
    }
#endif
    return ok_bgrx_to_bgr24_scalar4;
}

static inline void ok_pack_bgrx_to_bgr(const uint8_t *src, int src_stride,
                                       uint8_t *dst, int w, int h) {
    static ok_bgrx_fn_t cached_fn = NULL;
    ok_bgrx_fn_t fn = __atomic_load_n(&cached_fn, __ATOMIC_RELAXED);
    if (!fn) {
        fn = ok_bgrx_select_kernel();
        __atomic_store_n(&cached_fn, fn, __ATOMIC_RELAXED);
    }
    fn(src, src_stride, dst, w, h);
}

#endif
