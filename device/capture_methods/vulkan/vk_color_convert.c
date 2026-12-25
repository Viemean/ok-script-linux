#include <stdint.h>
#include <stddef.h>
#include <string.h>

#if defined(__x86_64__) && (defined(__GNUC__) || defined(__clang__))
#include <immintrin.h>
#define OK_VK_X86_SIMD 1
#endif

static inline uint32_t ab30_to_bgr0_scalar(uint32_t p) {
    return ((p >> 22) & 0x000000FFu)
         | ((p >> 4)  & 0x0000FF00u)
         | ((p << 14) & 0x00FF0000u);
}

static const uint8_t AB30_PERM64[64] = {
     0, 1, 2,   4, 5, 6,   8, 9,10,  12,13,14,
    16,17,18,  20,21,22,  24,25,26,  28,29,30,
    32,33,34,  36,37,38,  40,41,42,  44,45,46,
    48,49,50,  52,53,54,  56,57,58,  60,61,62,
     0, 0, 0,   0, 0, 0,   0, 0, 0,   0, 0, 0,  0, 0, 0, 0
};

static void ab30_to_bgr24_scalar(const uint32_t *src, uint8_t *dst,
                                 int width, int height, int stride_pixels) {
    for (int y = 0; y < height; y++) {
        const uint32_t *__restrict__ row_src = src + (size_t)y * (size_t)stride_pixels;
        uint8_t *__restrict__ row_dst = dst + (size_t)y * (size_t)width * 3;
        int x = 0;
        for (; x + 3 < width; x += 4) {
            uint32_t p0 = ab30_to_bgr0_scalar(row_src[x + 0]);
            uint32_t p1 = ab30_to_bgr0_scalar(row_src[x + 1]);
            uint32_t p2 = ab30_to_bgr0_scalar(row_src[x + 2]);
            uint32_t p3 = ab30_to_bgr0_scalar(row_src[x + 3]);
            uint32_t o0 = p0 | ((p1 & 0xFFu) << 24);
            uint32_t o1 = ((p1 >> 8) & 0xFFFFu) | ((p2 & 0xFFFFu) << 16);
            uint32_t o2 = ((p2 >> 16) & 0xFFu) | (p3 << 8);
            memcpy(row_dst + (size_t)x * 3 + 0, &o0, 4);
            memcpy(row_dst + (size_t)x * 3 + 4, &o1, 4);
            memcpy(row_dst + (size_t)x * 3 + 8, &o2, 4);
        }
        for (; x < width; x++) {
            uint32_t p = row_src[x];
            row_dst[x * 3 + 0] = (uint8_t)((p >> 22) & 0xFFu);
            row_dst[x * 3 + 1] = (uint8_t)((p >> 12) & 0xFFu);
            row_dst[x * 3 + 2] = (uint8_t)((p >> 2)  & 0xFFu);
        }
    }
}

#ifdef OK_VK_X86_SIMD
__attribute__((target("ssse3")))
static void ab30_to_bgr24_ssse3(const uint32_t *src, uint8_t *dst,
                                int width, int height, int stride_pixels) {
    const __m128i mask_b = _mm_set1_epi32(0x000000FF);
    const __m128i mask_g = _mm_set1_epi32(0x0000FF00);
    const __m128i mask_r = _mm_set1_epi32(0x00FF0000);
    const __m128i shuf = _mm_setr_epi8(
        0, 1, 2,  4, 5, 6,  8, 9, 10,  12, 13, 14,  -1, -1, -1, -1);

    for (int y = 0; y < height; y++) {
        const uint32_t *__restrict__ row_src = src + (size_t)y * (size_t)stride_pixels;
        uint8_t *__restrict__ row_dst = dst + (size_t)y * (size_t)width * 3;
        int x = 0;
        for (; x + 3 < width; x += 4) {
            __m128i p = _mm_loadu_si128((const __m128i *)(row_src + x));
            __m128i b = _mm_and_si128(_mm_srli_epi32(p, 22), mask_b);
            __m128i g = _mm_and_si128(_mm_srli_epi32(p, 4), mask_g);
            __m128i r = _mm_and_si128(_mm_slli_epi32(p, 14), mask_r);
            __m128i bgr0 = _mm_or_si128(_mm_or_si128(b, g), r);
            __m128i packed = _mm_shuffle_epi8(bgr0, shuf);
            _mm_storel_epi64((__m128i *)(row_dst + (size_t)x * 3), packed);
            uint32_t tail = (uint32_t)_mm_cvtsi128_si32(_mm_srli_si128(packed, 8));
            memcpy(row_dst + (size_t)x * 3 + 8, &tail, 4);
        }
        for (; x < width; x++) {
            uint32_t p = row_src[x];
            row_dst[x * 3 + 0] = (uint8_t)((p >> 22) & 0xFFu);
            row_dst[x * 3 + 1] = (uint8_t)((p >> 12) & 0xFFu);
            row_dst[x * 3 + 2] = (uint8_t)((p >> 2)  & 0xFFu);
        }
    }
}

__attribute__((target("avx2")))
static void ab30_to_bgr24_avx2(const uint32_t *src, uint8_t *dst,
                               int width, int height, int stride_pixels) {
    /* 16 像素 (4×12B) 仅用 lane 内 shuffle + 移位拼接为 3×16B 非重叠写入，避免跨 lane permute。 */
    const __m256i mask_b = _mm256_set1_epi32(0x000000FF);
    const __m256i mask_g = _mm256_set1_epi32(0x0000FF00);
    const __m256i mask_r = _mm256_set1_epi32(0x00FF0000);
    const __m256i shuf = _mm256_setr_epi8(
        0, 1, 2,  4, 5, 6,  8, 9, 10,  12, 13, 14,  -1, -1, -1, -1,
        0, 1, 2,  4, 5, 6,  8, 9, 10,  12, 13, 14,  -1, -1, -1, -1);

    for (int y = 0; y < height; y++) {
        const uint32_t *__restrict__ row_src = src + (size_t)y * (size_t)stride_pixels;
        uint8_t *__restrict__ row_dst = dst + (size_t)y * (size_t)width * 3;
        int x = 0;
        for (; x + 15 < width; x += 16) {
            __m256i p0 = _mm256_loadu_si256((const __m256i *)(row_src + x));
            __m256i p1 = _mm256_loadu_si256((const __m256i *)(row_src + x + 8));
            __m256i b0 = _mm256_or_si256(_mm256_or_si256(
                _mm256_and_si256(_mm256_srli_epi32(p0, 22), mask_b),
                _mm256_and_si256(_mm256_srli_epi32(p0, 4), mask_g)),
                _mm256_and_si256(_mm256_slli_epi32(p0, 14), mask_r));
            __m256i b1 = _mm256_or_si256(_mm256_or_si256(
                _mm256_and_si256(_mm256_srli_epi32(p1, 22), mask_b),
                _mm256_and_si256(_mm256_srli_epi32(p1, 4), mask_g)),
                _mm256_and_si256(_mm256_slli_epi32(p1, 14), mask_r));
            __m256i sh0 = _mm256_shuffle_epi8(b0, shuf);
            __m256i sh1 = _mm256_shuffle_epi8(b1, shuf);
            __m128i c0 = _mm256_castsi256_si128(sh0);
            __m128i c1 = _mm256_extracti128_si256(sh0, 1);
            __m128i c2 = _mm256_castsi256_si128(sh1);
            __m128i c3 = _mm256_extracti128_si256(sh1, 1);
            __m128i o0 = _mm_or_si128(c0, _mm_slli_si128(c1, 12));
            __m128i o1 = _mm_or_si128(_mm_srli_si128(c1, 4), _mm_slli_si128(c2, 8));
            __m128i o2 = _mm_or_si128(_mm_srli_si128(c2, 8), _mm_slli_si128(c3, 4));
            uint8_t *out = row_dst + (size_t)x * 3;
            _mm_storeu_si128((__m128i *)(out + 0), o0);
            _mm_storeu_si128((__m128i *)(out + 16), o1);
            _mm_storeu_si128((__m128i *)(out + 32), o2);
        }
        for (; x < width; x++) {
            uint32_t p = row_src[x];
            row_dst[x * 3 + 0] = (uint8_t)((p >> 22) & 0xFFu);
            row_dst[x * 3 + 1] = (uint8_t)((p >> 12) & 0xFFu);
            row_dst[x * 3 + 2] = (uint8_t)((p >> 2)  & 0xFFu);
        }
    }
}

__attribute__((target("avx512f,avx512bw,avx512vl,avx512vbmi")))
static void ab30_to_bgr24_avx512_vbmi(const uint32_t *src, uint8_t *dst,
                                      int width, int height, int stride_pixels) {
    /* 64 像素 (4×64B 输入) 经 VBMI 压缩为 4×48B，再拼成 3×64B 完整 cache line 写入。 */
    const __m512i mask_b = _mm512_set1_epi32(0x000000FF);
    const __m512i mask_g = _mm512_set1_epi32(0x0000FF00);
    const __m512i mask_r = _mm512_set1_epi32(0x00FF0000);
    const __m512i perm = _mm512_loadu_si512(AB30_PERM64);
    const __m512i idx_o0_s1 = _mm512_setr_epi32(0,0,0,0,0,0,0,0,0,0,0,0, 0,1,2,3);
    const __m512i idx_o1_s1 = _mm512_setr_epi32(4,5,6,7,8,9,10,11, 0,0,0,0,0,0,0,0);
    const __m512i idx_o1_s2 = _mm512_setr_epi32(0,0,0,0,0,0,0,0, 0,1,2,3,4,5,6,7);
    const __m512i idx_o2_s2 = _mm512_setr_epi32(8,9,10,11, 0,0,0,0,0,0,0,0,0,0,0,0);
    const __m512i idx_o2_s3 = _mm512_setr_epi32(0,0,0,0, 0,1,2,3,4,5,6,7,8,9,10,11);

    for (int y = 0; y < height; y++) {
        const uint32_t *__restrict__ row_src = src + (size_t)y * (size_t)stride_pixels;
        uint8_t *__restrict__ row_dst = dst + (size_t)y * (size_t)width * 3;
        int x = 0;
        for (; x + 63 < width; x += 64) {
            __m512i p0 = _mm512_loadu_si512((const __m512i *)(row_src + x));
            __m512i p1 = _mm512_loadu_si512((const __m512i *)(row_src + x + 16));
            __m512i p2 = _mm512_loadu_si512((const __m512i *)(row_src + x + 32));
            __m512i p3 = _mm512_loadu_si512((const __m512i *)(row_src + x + 48));
            __m512i s0 = _mm512_permutexvar_epi8(perm, _mm512_or_si512(_mm512_or_si512(
                _mm512_and_si512(_mm512_srli_epi32(p0, 22), mask_b),
                _mm512_and_si512(_mm512_srli_epi32(p0, 4), mask_g)),
                _mm512_and_si512(_mm512_slli_epi32(p0, 14), mask_r)));
            __m512i s1 = _mm512_permutexvar_epi8(perm, _mm512_or_si512(_mm512_or_si512(
                _mm512_and_si512(_mm512_srli_epi32(p1, 22), mask_b),
                _mm512_and_si512(_mm512_srli_epi32(p1, 4), mask_g)),
                _mm512_and_si512(_mm512_slli_epi32(p1, 14), mask_r)));
            __m512i s2 = _mm512_permutexvar_epi8(perm, _mm512_or_si512(_mm512_or_si512(
                _mm512_and_si512(_mm512_srli_epi32(p2, 22), mask_b),
                _mm512_and_si512(_mm512_srli_epi32(p2, 4), mask_g)),
                _mm512_and_si512(_mm512_slli_epi32(p2, 14), mask_r)));
            __m512i s3 = _mm512_permutexvar_epi8(perm, _mm512_or_si512(_mm512_or_si512(
                _mm512_and_si512(_mm512_srli_epi32(p3, 22), mask_b),
                _mm512_and_si512(_mm512_srli_epi32(p3, 4), mask_g)),
                _mm512_and_si512(_mm512_slli_epi32(p3, 14), mask_r)));
            __m512i o0 = _mm512_mask_permutexvar_epi32(s0, 0xF000, idx_o0_s1, s1);
            __m512i o1 = _mm512_mask_permutexvar_epi32(
                _mm512_permutexvar_epi32(idx_o1_s1, s1), 0xFF00, idx_o1_s2, s2);
            __m512i o2 = _mm512_mask_permutexvar_epi32(
                _mm512_permutexvar_epi32(idx_o2_s2, s2), 0xFFF0, idx_o2_s3, s3);
            uint8_t *out = row_dst + (size_t)x * 3;
            _mm512_storeu_si512((__m512i *)(out + 0), o0);
            _mm512_storeu_si512((__m512i *)(out + 64), o1);
            _mm512_storeu_si512((__m512i *)(out + 128), o2);
        }
        for (; x < width; x++) {
            uint32_t p = row_src[x];
            row_dst[x * 3 + 0] = (uint8_t)((p >> 22) & 0xFFu);
            row_dst[x * 3 + 1] = (uint8_t)((p >> 12) & 0xFFu);
            row_dst[x * 3 + 2] = (uint8_t)((p >> 2)  & 0xFFu);
        }
    }
}
#endif

typedef void (*ab30_fn_t)(const uint32_t *, uint8_t *, int, int, int);

static ab30_fn_t select_ab30_kernel(void) {
#ifdef OK_VK_X86_SIMD
    if (__builtin_cpu_supports("avx512f") &&
        __builtin_cpu_supports("avx512bw") &&
        __builtin_cpu_supports("avx512vl") &&
        __builtin_cpu_supports("avx512vbmi")) {
        return ab30_to_bgr24_avx512_vbmi;
    }
    if (__builtin_cpu_supports("avx2")) {
        return ab30_to_bgr24_avx2;
    }
    if (__builtin_cpu_supports("ssse3")) {
        return ab30_to_bgr24_ssse3;
    }
#endif
    return ab30_to_bgr24_scalar;
}

static ab30_fn_t g_ab30_kernel = NULL;

void ab30_to_bgr24(const uint32_t *src, uint8_t *dst, int width, int height, int stride_pixels) {
    ab30_fn_t fn = __atomic_load_n(&g_ab30_kernel, __ATOMIC_RELAXED);
    if (!fn) {
        fn = select_ab30_kernel();
        __atomic_store_n(&g_ab30_kernel, fn, __ATOMIC_RELAXED);
    }
    fn(src, dst, width, height, stride_pixels);
}
