/* ScummVM - Graphic Adventure Engine
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 */

#define FORBIDDEN_SYMBOL_ALLOW_ALL
#define FORBIDDEN_SYMBOL_EXCEPTION_FILE

#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <sys/time.h>

#include "backends/events/default/default-events.h"
#include "backends/mixer/null/null-mixer.h"
#include "backends/modular-backend.h"
#include "backends/saves/default/default-saves.h"
#include "backends/timer/default/default-timer.h"
#include "base/main.h"
#include "common/config-manager.h"
#include "common/fs.h"
#include "common/system.h"
#include "common/text_entry.h"
#include "engines/engine.h"
#include "engines/metaengine.h"
#include "esp-graphics.h"
#include "esp-mutex.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "audio_pcm.h"
#include "board.h"
#include "device_input.h"
#include "esp-mixer.h"
#include "sdkconfig.h"
#include "posixesp-fs-factory.h"
#include "resume_state.h"
#include "scummvm_backend.h"
#include "memory_diagnostics.h"
#include "text_input.h"
#include "touch_gesture.h"

// engines/engine.cpp: true once ScummVM's launch splash has been shown.
extern bool splash;

static const char *TAG = "scummvm";
static constexpr uint32_t SCUMMVM_TASK_STACK_BYTES = 64 * 1024;
// Backend-owned speaker volume. The EOB Camp -> Preferences row shows when
// these defaults exist, cycles 1..levels in the application domain and calls
// applyBackendSettings().
static const char *const DEVICE_VOLUME_KEY = "device_volume";
static const char *const DEVICE_VOLUME_LEVELS_KEY = "device_volume_levels";
// Game chosen by the boot selector or resume record (#71).
static char activeGame[RESUME_GAME_MAX] = RESUME_LEGACY_GAME;
static char activePath[RESUME_PATH_MAX] = "";
#if CONFIG_BEHOLDER_RESUME_ON_BOOT
// Each game has a record naming the save last committed during its gameplay
// (#68, #71). Every boot shows the game selector; choosing a game resumes
// that record's save only when Game auto save is On and the save is still
// usable (resume_decide). Quits and returns to the title keep the record, so
// a later selection re-evaluates it; saves and autosaves are never removed.
static const char *resumeDir = RESUME_RECORD_DIR;
static const char *resumeLegacy = RESUME_LEGACY_PATH;
// Saves written before the engine first allows saving (e.g. EOB's import of
// the original "Quick Start Party") are not gameplay and are not recorded.
static bool resumeArmed = false;
static bool gameAutosaveEnabled = true;
// A resume was started this session and has not reached gameplay yet. Its
// record carries attempt=1 until then, so a failed load is not retried.
static bool resumeAttempt = false;
static char resumeSave[RESUME_NAME_MAX];

static void resumeDropTarget();

static void applyGameAutosaveSetting() {
	const bool enabled = ConfMan.getBool("game_autosave", Common::ConfigManager::kApplicationDomain);
	if (enabled != gameAutosaveEnabled) {
		gameAutosaveEnabled = enabled;
		resumeArmed = false;
		resumeDropTarget();
	}
}

static resume_write_t resumeWrite(const char *save, bool attempt) {
	resume_record_t record = {};
	char file[256];
	if (!resume_record_file(file, sizeof(file), resumeDir, activeGame))
		return RESUME_WRITE_ERROR;
	snprintf(record.game, sizeof(record.game), "%s", activeGame);
	snprintf(record.path, sizeof(record.path), "%s", activePath);
	snprintf(record.save, sizeof(record.save), "%s", save);
	record.attempt = attempt;
	return resume_record_write(file, &record);
}

static void resumeSaveCommitted(const Common::String &path) {
	const char *slash = strrchr(path.c_str(), '/');
	const char *name = slash ? slash + 1 : path.c_str();
	if (gameAutosaveEnabled && resumeArmed && resumeWrite(name, false) == RESUME_WRITE_ERROR)
		ESP_LOGW("resume", "cannot record resume save %s errno=%d", name, errno);
}

// Toggling Game auto save drops the resume target, so switching it back On
// never resurrects an older save.
static void resumeDropTarget() {
	resumeAttempt = false;
	if (resumeWrite(RESUME_MARKER_TITLE, false) == RESUME_WRITE_ERROR)
		ESP_LOGW("resume", "cannot record auto save toggle errno=%d", errno);
}

// The engine allows saving: gameplay was reached. Saves are recorded from
// now on, and a resumed save has loaded, so a later selection may resume it
// again.
static void resumeGameplayReached() {
	resumeArmed = true;
	if (!resumeAttempt)
		return;
	resumeAttempt = false;
	if (resumeWrite(resumeSave, false) == RESUME_WRITE_ERROR)
		ESP_LOGW("resume", "cannot record resumed %s errno=%d", resumeSave, errno);
	else
		ESP_LOGI("resume", "%s reached gameplay", resumeSave);
}

static bool saveUsable(const char *name, int slot, void *) {
	if (!g_engine || g_engine->getSaveStateName(slot) != name)
		return false;
	const Common::String target = ConfMan.getActiveDomainName();
	// listSaves only lists saves whose header the engine can read.
	for (const SaveStateDescriptor &save : g_engine->getMetaEngine()->listSaves(target.c_str())) {
		if (save.getSaveSlot() == slot)
			return true;
	}
	return false;
}

static bool resetIsCrash(esp_reset_reason_t reason) {
	switch (reason) {
	case ESP_RST_PANIC:
	case ESP_RST_INT_WDT:
	case ESP_RST_TASK_WDT:
	case ESP_RST_WDT:
	case ESP_RST_CPU_LOCKUP:
		return true;
	default:
		return false;
	}
}
#endif
static_assert(Common::KEYCODE_LAST == 357, "update serial keycode validation for ScummVM");
extern "C" OSystem *OSystem_esp32_create(void);

static void textEntryChanged(bool active, const Common::TextEntryInfo *, void *) {
	touch_gesture_set_text_entry(active);
}

class OSystem_esp32 final : public ModularMixerBackend,
                            public ModularGraphicsBackend,
                            public Common::EventSource {
public:
	OSystem_esp32() {
		_fsFactory = new POSIXESPFilesystemFactory();
		_mousePos = Common::Point(0, 0);
	}

	~OSystem_esp32() override {
		Common::setTextEntryCallback(nullptr, nullptr);
		touch_gesture_set_text_entry(false);
	}

	void initBackend() override {
		_timerManager = new DefaultTimerManager();
		_eventManager = new DefaultEventManager(this);
		_savefileManager = new DefaultSaveFileManager();

		EspGraphicsManager *graphics = new EspGraphicsManager();
		_graphicsManager = graphics;
		graphics->init();

#if CONFIG_BEHOLDER_AUDIO
		const audio_sink_t *sink = board_audio_open();
		if (sink) {
			_mixerManager = new EspMixerManager(sink);
			if (sink->set_volume_db) {
				_audioSink = sink;
				ConfMan.registerDefault(DEVICE_VOLUME_LEVELS_KEY, AUDIO_VOLUME_LEVELS);
				ConfMan.registerDefault(DEVICE_VOLUME_KEY, AUDIO_VOLUME_DEFAULT_LEVEL);
				applyBackendSettings();
			}
		} else
			ESP_LOGW(TAG, "board audio unavailable; using the silent mixer");
#endif
		if (!_mixerManager)
			_mixerManager = new NullMixerManager();
		_mixerManager->init();

		ConfMan.registerDefault("savepath", Common::Path("/scummvm-data/saves"));
#if CONFIG_BEHOLDER_RESUME_ON_BOOT
		// Overrides ScummVM's 300 s default; an ini value still wins.
		ConfMan.registerDefault("autosave_period", CONFIG_BEHOLDER_AUTOSAVE_PERIOD_S);
		ConfMan.registerDefault("game_autosave", true);
		// The saved setting is the starting state, not a toggle.
		gameAutosaveEnabled = ConfMan.getBool("game_autosave", Common::ConfigManager::kApplicationDomain);
#endif
		// The boot loading splash (Torchgate art with "Powered by ScummVM")
		// replaces ScummVM's own launch splash and its 600 ms hold (#71).
		splash = true;
		Common::setTextEntryCallback(textEntryChanged, nullptr);
		BaseBackend::initBackend();
		ESP_LOGI(TAG, "backend ready; free internal=%u psram=%u",
		         (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
		         (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
		memory_checkpoint("backend-ready");
	}

	void applyBackendSettings() override {
#if CONFIG_BEHOLDER_RESUME_ON_BOOT
		if (ConfMan.hasDefault("game_autosave"))
			applyGameAutosaveSetting();
#endif
		if (!_audioSink)
			return;
		int level = CLIP<int>(ConfMan.getInt(DEVICE_VOLUME_KEY), 1, AUDIO_VOLUME_LEVELS);
		int db = audio_volume_db(level);
		esp_err_t err = _audioSink->set_volume_db(_audioSink->ctx, db);
		if (err == ESP_OK)
			ESP_LOGI(TAG, "device volume level %d/%d (%d dB)", level, AUDIO_VOLUME_LEVELS, db);
		else
			ESP_LOGW(TAG, "device volume level %d failed: %s", level, esp_err_to_name(err));
	}

	void engineInit() override {
		memory_checkpoint("engine-start");
#if CONFIG_BEHOLDER_RESUME_ON_BOOT
		resumeArmed = false;
		applyGameAutosaveSetting();
		posixesp_watch_saves(ConfMan.getPath("savepath").toString('/'), resumeSaveCommitted);
		// Read by the engine (vendored, #68): list the autosave first in EOB's
		// load menu, and retry a disallowed autosave as soon as saving is
		// allowed instead of 5 minutes later.
		ConfMan.setBool("eob_load_menu_autosave", true, Common::ConfigManager::kTransientDomain);
		ConfMan.setBool("eob_autosave_message", true, Common::ConfigManager::kTransientDomain);
		ConfMan.setBool("autosave_retry_when_allowed", true, Common::ConfigManager::kTransientDomain);
		selectResumeSlot();
#endif
#if CONFIG_BEHOLDER_QUIT_TO_TITLE
		// Read by the engine (vendored, #68): EOB's Camp -> Quit Game returns
		// to the title menu in-process instead of ending the engine.
		ConfMan.setBool("eob_quit_to_title", true, Common::ConfigManager::kTransientDomain);
#endif
	}

	// kFeatureNoQuit keeps scummvm_main running, so a quit (title-menu Quit,
	// party death, other engines) or Return to Launcher would open the
	// ScummVM launcher. Restart into the boot game selector instead (#71);
	// the resume record, saves and autosaves stay. With
	// BEHOLDER_QUIT_TO_TITLE, EOB's Camp -> Quit Game stays in the engine and
	// returns to its title menu (see pollEvent). Engine start-up errors keep
	// ScummVM's error dialog.
	void engineDone() override {
#if CONFIG_BEHOLDER_RESUME_ON_BOOT
		posixesp_watch_saves(Common::String(), nullptr);
		resumeArmed = false;
#endif
		// Engine::quitGame() (EOB's Camp Quit) only queues EVENT_QUIT; the
		// engine can exit before it is polled, so check Engine::shouldQuit(),
		// which also covers the event manager's quit/return flags.
		if (!Engine::shouldQuit())
			return;
		ESP_LOGI(TAG, "%s quit; restarting to the game selector", activeGame);
		esp_restart();
	}

	bool pollEvent(Common::Event &event) override {
		static_cast<DefaultTimerManager *>(getTimerManager())->checkTimers();
#if CONFIG_BEHOLDER_RESUME_ON_BOOT
		if (gameAutosaveEnabled && !resumeArmed && g_engine && g_engine->canSaveAutosaveCurrently())
			resumeGameplayReached();
		// Set by the engine when Camp -> Quit Game reached the title menu
		// in-process. Nothing is loaded here; the record is kept so a later
		// selection re-evaluates it. Saves are recorded again from gameplay.
		if (ConfMan.hasKey("eob_returned_to_title", Common::ConfigManager::kTransientDomain) &&
		    ConfMan.getBool("eob_returned_to_title", Common::ConfigManager::kTransientDomain)) {
			ConfMan.setBool("eob_returned_to_title", false, Common::ConfigManager::kTransientDomain);
			resumeArmed = false;
			ESP_LOGI("resume", "returned to the title in-process");
		}
#endif
		event.type = Common::EVENT_INVALID;
		if (nextTextEvent(event)) return true;

		device_input_event_t input;
		while (device_poll_input(&input)) {
			if (input.opcode == 0x21 && input.length == 3) {
				uint16 code = input.payload[1] | (uint16)input.payload[2] << 8;
				if (!code || code >= Common::KEYCODE_LAST) {
					ESP_LOGE(TAG, "invalid injected keycode=%u", code);
					continue;
				}
				uint16 ascii = code <= 127 ? code : 0;
				if (code >= Common::KEYCODE_KP0 && code <= Common::KEYCODE_KP9)
					ascii = '0' + code - Common::KEYCODE_KP0;
				if (code == Common::KEYCODE_KP_ENTER) ascii = '\r';
				event.type = input.payload[0] ? Common::EVENT_KEYDOWN : Common::EVENT_KEYUP;
				event.kbd = Common::KeyState(static_cast<Common::KeyCode>(code), ascii);
				return true;
			}
			if (input.opcode == 0x22) {
				if (!text_input_start(&_textInput, input.payload, input.length)) {
					ESP_LOGE(TAG, "cannot queue injected text");
					continue;
				}
				if (nextTextEvent(event)) return true;
				continue;
			}
			const bool mouse = input.opcode == 0x23 && input.length == 6 && input.payload[1] <= 1;
			if ((!mouse && (input.opcode != 0x20 || input.length != 5)) || input.payload[0] > 2) {
				continue;
			}
			const unsigned offset = mouse ? 2 : 1;
			const bool right = mouse && input.payload[1] == 1;
			const int panelX = input.payload[offset] | (int)input.payload[offset + 1] << 8;
			const int panelY = input.payload[offset + 2] | (int)input.payload[offset + 3] << 8;
			int x = panelX;
			int y = panelY;
			EspGraphicsManager *graphics = static_cast<EspGraphicsManager *>(_graphicsManager);
			if (!_graphicsManager->isOverlayVisible() &&
			    !graphics->mapPanelPoint(panelX, panelY, x, y)) {
				continue;
			}
			_mousePos = Common::Point(x, y);
			graphics->warpMouse(x, y);
			if (input.payload[0] == 0) {
				event.type = right ? Common::EVENT_RBUTTONDOWN : Common::EVENT_LBUTTONDOWN;
			} else if (input.payload[0] == 2) {
				event.type = right ? Common::EVENT_RBUTTONUP : Common::EVENT_LBUTTONUP;
			} else {
				event.type = Common::EVENT_MOUSEMOVE;
			}
			event.mouse = _mousePos;
			return true;
		}
		return false;
	}

	Common::MutexInternal *createMutex() override {
		return createEspMutexInternal();
	}

	uint32 getMillis(bool skipRecord = false) override {
		(void)skipRecord;
		return (uint32)(esp_timer_get_time() / 1000);
	}

	void delayMillis(uint msecs) override {
		TickType_t ticks = pdMS_TO_TICKS(msecs);
		// Sub-tick waits still need to yield to the idle task.
		if (msecs && !ticks) ticks = 1;
		vTaskDelay(ticks);
	}

	void getTimeAndDate(TimeDate &date, bool skipRecord = false) const override {
		(void)skipRecord;
		time_t now = time(nullptr);
		struct tm localTime;
		localtime_r(&now, &localTime);
		date.tm_sec = localTime.tm_sec;
		date.tm_min = localTime.tm_min;
		date.tm_hour = localTime.tm_hour;
		date.tm_mday = localTime.tm_mday;
		date.tm_mon = localTime.tm_mon;
		date.tm_year = localTime.tm_year;
		date.tm_wday = localTime.tm_wday;
	}

	void quit() override {
		esp_restart();
	}

	void logMessage(LogMessageType::Type type, const char *message) override {
		if (type == LogMessageType::kInfo || type == LogMessageType::kDebug) {
			ESP_LOGI(TAG, "%s", message);
		} else {
			ESP_LOGW(TAG, "%s", message);
		}
	}

	void addSysArchivesToSearchSet(Common::SearchSet &searchSet, int priority) override {
		searchSet.add("engine-data", new Common::FSDirectory("/scummvm-data/", 1), priority);
	}

protected:
	Common::Path getDefaultConfigFileName() override {
		return "/scummvm-data/scummvm.ini";
	}

	Common::Path getDefaultLogFileName() override {
		return "/scummvm-data/scummvm.log";
	}

private:
#if CONFIG_BEHOLDER_RESUME_ON_BOOT
	// Runs between engine construction and Engine::run(), where Kyra reads
	// save_slot, so the target and its save naming are known. The selector
	// chose this game; decide here whether it resumes (#71).
	void selectResumeSlot() {
		resume_record_t record;
		const bool haveRecord = resume_record_load(resumeDir, resumeLegacy, activeGame, &record);
		int slot = -1;
		const resume_decision_t decision =
			resume_decide(gameAutosaveEnabled, haveRecord ? &record : nullptr, activeGame,
			              resetIsCrash(esp_reset_reason()), saveUsable, nullptr, &slot);
		if (decision == RESUME_LOAD && resumeWrite(record.save, true) == RESUME_WRITE_ERROR) {
			ESP_LOGW("resume", "%s: cannot record the resume attempt errno=%d; starting with the intro",
			         activeGame, errno);
		} else if (decision == RESUME_LOAD) {
			snprintf(resumeSave, sizeof(resumeSave), "%s", record.save);
			resumeAttempt = true;
			ConfMan.setInt("save_slot", slot, Common::ConfigManager::kTransientDomain);
			ESP_LOGI("resume", "%s: resuming %s (slot %d)", activeGame, record.save, slot);
			return;
		} else {
			ESP_LOGI("resume", "%s: %s (%s); starting with the intro", activeGame,
			         resume_decision_name(decision), haveRecord ? record.save : "-");
		}
		ConfMan.setInt("save_slot", -1, Common::ConfigManager::kTransientDomain);
	}
#endif

	bool nextTextEvent(Common::Event &event) {
		uint16 character;
		bool pressed;
		if (!text_input_next(&_textInput, &character, &pressed)) return false;
		uint16 code = character;
		byte flags = 0;
		if (character >= 'A' && character <= 'Z') {
			code = character + ('a' - 'A');
			flags = Common::KBD_SHIFT;
		} else if (character == '~') {
			code = Common::KEYCODE_TILDE;
		} else if (character > 127) {
			code = Common::KEYCODE_INVALID;
		}
		event.type = pressed ? Common::EVENT_KEYDOWN : Common::EVENT_KEYUP;
		event.kbd = Common::KeyState(static_cast<Common::KeyCode>(code), character, flags);
		return true;
	}

	Common::Point _mousePos;
	text_input_t _textInput = {};
	const audio_sink_t *_audioSink = nullptr;
};

static void scummvm_task(void *argument) {
	(void)argument;
	static char gameArg[16 + RESUME_GAME_MAX];
	static char pathArg[16 + RESUME_PATH_MAX];
	snprintf(gameArg, sizeof(gameArg), "--game=%s", activeGame);
	snprintf(pathArg, sizeof(pathArg), "--path=%s", activePath);
	const char *argv[] = {
		"scummvm",
		gameArg,
		pathArg,
		"--extrapath=/scummvm-data",
		"--auto-detect",
		// EOB touch decisions ("eob-touch: ...") go to the serial log for
		// automated device checks; the channel is quiet unless touched.
		"--debugflags=Touch",
	};
	ESP_LOGI(TAG, "starting read-only %s detection at %s; engine data=/scummvm-data",
	         activeGame, activePath);
	ESP_LOGI(TAG, "before ScummVM free internal=%u psram=%u",
	         (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
	         (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
	int result = scummvm_main(sizeof(argv) / sizeof(argv[0]), argv);
	ESP_LOGI(TAG, "scummvm_main returned %d; free internal=%u psram=%u",
	         result, (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
	         (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
	// Usually a detection failure; the restart returns to the game selector.
	vTaskDelay(pdMS_TO_TICKS(2000));
	esp_restart();
}

extern "C" esp_err_t scummvm_backend_start(const char *game, const char *path) {
	if (!resume_game_valid(game) || !path || path[0] != '/' || !resume_path_valid(path))
		return ESP_ERR_INVALID_ARG;
	snprintf(activeGame, sizeof(activeGame), "%s", game);
	snprintf(activePath, sizeof(activePath), "%s", path);
	memory_diagnostics_init();
	g_system = OSystem_esp32_create();
	if (!g_system) {
		return ESP_ERR_NO_MEM;
	}
	heap_caps_malloc_extmem_enable(0);
	memory_checkpoint("before-scummvm-task");
	if (xTaskCreatePinnedToCore(scummvm_task, "scummvm", SCUMMVM_TASK_STACK_BYTES,
	                            nullptr, 4, nullptr, 1) != pdPASS) {
		return ESP_ERR_NO_MEM;
	}
	return ESP_OK;
}

extern "C" OSystem *OSystem_esp32_create(void) {
	return new OSystem_esp32();
}
