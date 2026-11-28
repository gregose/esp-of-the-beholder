// SPDX-License-Identifier: GPL-3.0-or-later
#include "memory_diagnostics.h"

#include "esp_attr.h"
#if __XTENSA__
#include "esp_cpu_utils.h"
#endif
#include "esp_debug_helpers.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_memory_utils.h"
#include "esp_rom_sys.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "memory";
static unsigned failed_count;

static void IRAM_ATTR allocation_failed(size_t size, uint32_t caps, const char *function)
{
    unsigned count = __atomic_fetch_add(&failed_count, 1, __ATOMIC_RELAXED);
    if (count < 8) {
        esp_rom_printf(DRAM_STR("ALLOC_FAIL size=%u caps=0x%x count=%u Backtrace:"),
                       (unsigned)size, (unsigned)caps, count + 1);
#if __XTENSA__
        esp_backtrace_frame_t frame = {0};
        esp_backtrace_get_start(&frame.pc, &frame.sp, &frame.next_pc);
        for (unsigned i = 0; i < 6 && esp_stack_ptr_is_sane(frame.sp); ++i) {
            esp_rom_printf(DRAM_STR(" 0x%08x:0x%08x"),
                           (unsigned)esp_cpu_process_stack_pc(frame.pc), (unsigned)frame.sp);
            if (!frame.next_pc || !esp_backtrace_get_next_frame(&frame)) break;
        }
#else
        /* RISC-V has no runtime unwinder without frame pointers; the heap
         * hook's caller is enough to find the failing allocation site. */
        esp_rom_printf(DRAM_STR(" 0x%08x:0x%08x"),
                       (unsigned)(uintptr_t)__builtin_return_address(0),
                       (unsigned)(uintptr_t)__builtin_frame_address(0));
#endif
        esp_rom_printf(DRAM_STR("\n"));
    }
    (void)function;
}

void memory_diagnostics_init(void)
{
    ESP_ERROR_CHECK(heap_caps_register_failed_alloc_callback(allocation_failed));
}

void memory_checkpoint(const char *label)
{
    const uint32_t caps[] = {MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT,
                             MALLOC_CAP_DMA | MALLOC_CAP_8BIT,
                             MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT,
                             MALLOC_CAP_RTCRAM | MALLOC_CAP_8BIT};
    const char *names[] = {"internal", "dma", "spiram", "rtcram"};
    for (unsigned i = 0; i < sizeof(caps) / sizeof(caps[0]); ++i) {
        ESP_LOGI(TAG, "%s %s free=%u largest=%u min=%u", label, names[i],
                 (unsigned)heap_caps_get_free_size(caps[i]),
                 (unsigned)heap_caps_get_largest_free_block(caps[i]),
                 (unsigned)heap_caps_get_minimum_free_size(caps[i]));
    }
    ESP_LOGI(TAG, "%s stack_high_water_bytes=%u allocation_failures=%u", label,
             (unsigned)uxTaskGetStackHighWaterMark(NULL),
             __atomic_load_n(&failed_count, __ATOMIC_RELAXED));
}
