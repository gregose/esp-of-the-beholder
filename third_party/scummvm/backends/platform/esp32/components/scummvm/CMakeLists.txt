
#Enable engines to compile in here.
# T-Deck S3 starter set — small and fast to build. Add more once the
# base system is stable (see README for the full list of candidates).
set(ENGINES kyra)

#Sub-engines (indicated by a dash in the ./configure help)
set(SUBENGINES eob)

#Note you may need to delete the build/ directory to force a reconfigure after
#changing this.

#These are heuristics... technically the lib name could be entirely different from
#the engine name, but for now it seems to work.
foreach(engine ${ENGINES})
	list(APPEND ENGINE_LIBS "engines/${engine}/lib${engine}.a")
endforeach()
foreach(engine ${ENGINES} ${SUBENGINES})
	list(APPEND ENGINE_SW "--enable-engine=${engine}")
endforeach()



#The libs compiled by scummvm 'make libs' as defined in esp32.mk
set(LIBS libdetect.a base/libbase.a ${ENGINE_LIBS}
	engines/libengines.a gui/libgui.a backends/libbackends.a
	video/libvideo.a image/libimage.a graphics/libgraphics.a
	audio/libaudio.a math/libmath.a common/libcommon.a
	common/compression/libcompression.a common/formats/libformats.a
	)

# Make ScummVM source and generated files separate build inputs.
file(REAL_PATH ${COMPONENT_DIR}/../../../../.. SCUMMVM_DIR)
set(SCUMMVM_BUILD_DIR "${CMAKE_BINARY_DIR}/scummvm-build/build")
file(MAKE_DIRECTORY "${SCUMMVM_BUILD_DIR}")

list(TRANSFORM LIBS PREPEND "${SCUMMVM_BUILD_DIR}/")

idf_component_register(
	SRCS
		"${SCUMMVM_DIR}/backends/fs/posix/posix-fs.cpp"
		"${SCUMMVM_DIR}/backends/fs/posix/posix-iostream.cpp"
		"${SCUMMVM_DIR}/backends/mixer/null/null-mixer.cpp"
	INCLUDE_DIRS "${SCUMMVM_DIR}/" "${SCUMMVM_BUILD_DIR}"
	WHOLE_ARCHIVE
)
set_source_files_properties(
	"${SCUMMVM_DIR}/backends/fs/posix/posix-fs.cpp"
	"${SCUMMVM_DIR}/backends/fs/posix/posix-iostream.cpp"
	PROPERTIES COMPILE_DEFINITIONS "POSIX;HAVE_CONFIG_H"
)
set_source_files_properties(
	"${SCUMMVM_DIR}/backends/mixer/null/null-mixer.cpp"
	PROPERTIES COMPILE_DEFINITIONS HAVE_CONFIG_H
)
idf_build_set_property(COMPILE_OPTIONS "-Wno-error=deprecated-enum-float-conversion" APPEND)
idf_build_set_property(COMPILE_OPTIONS "-Wno-error=reorder" APPEND)

include(ExternalProject)

idf_build_set_property(COMPILE_OPTIONS "-Wno-format" APPEND)

get_property(COMPILE_FLAGS GLOBAL PROPERTY COMPILE_FLAGS)
string(REPLACE "\"" "" CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS}")
string(REPLACE "\"" "" CMAKE_C_FLAGS "${CMAKE_C_FLAGS}")
string(APPEND CMAKE_CXX_FLAGS " -frtti")

# ExternalProject does not inherit IDF's target compile options.
if(CONFIG_COMPILER_OPTIMIZATION_PERF)
	set(SCUMMVM_OPTIMIZATION "-O2")
elseif(CONFIG_COMPILER_OPTIMIZATION_SIZE)
	set(SCUMMVM_OPTIMIZATION "-Os")
elseif(CONFIG_COMPILER_OPTIMIZATION_NONE)
	set(SCUMMVM_OPTIMIZATION "-O0")
else()
	set(SCUMMVM_OPTIMIZATION "-Og")
endif()
set(SCUMMVM_ASSERT_FLAGS "")
if(CONFIG_COMPILER_OPTIMIZATION_ASSERTIONS_DISABLE)
	set(SCUMMVM_ASSERT_FLAGS "-DNDEBUG")
endif()

# Use the IDF-selected compiler prefix (for example xtensa-esp32s3-elf or
# riscv32-esp-elf); the target flags arrive through CMAKE_C_FLAGS.
get_filename_component(compilerfile ${CMAKE_C_COMPILER} NAME)
string(REGEX REPLACE "-gcc(\\.exe)?$" "" hostalias "${compilerfile}")
if(hostalias STREQUAL compilerfile)
	message(FATAL_ERROR "Cannot derive the ScummVM host alias from ${CMAKE_C_COMPILER}")
endif()

externalproject_add(scummvm_build
	PREFIX "${CMAKE_BINARY_DIR}/scummvm-build"
	SOURCE_DIR "${SCUMMVM_DIR}"
	BINARY_DIR "${SCUMMVM_BUILD_DIR}"
	CONFIGURE_COMMAND ${CMAKE_COMMAND} -E env
		HOST_ALIAS=${hostalias}
		"CXXFLAGS=${CMAKE_CXX_FLAGS} ${SCUMMVM_OPTIMIZATION} ${SCUMMVM_ASSERT_FLAGS} -DESP_PLATFORM=1"
		"CFLAGS=${CMAKE_C_FLAGS} ${SCUMMVM_OPTIMIZATION} ${SCUMMVM_ASSERT_FLAGS} -DESP_PLATFORM=1"
		"${SCUMMVM_DIR}/configure" --host=esp32 --disable-optimizations --disable-vkeybd --disable-all-engines --disable-detection-full --disable-mt32emu ${ENGINE_SW}
	BUILD_ALWAYS 0
	BUILD_COMMAND ${CMAKE_COMMAND} -E env
		"CC=${CMAKE_C_COMPILER}"
		"CFLAGS=${CMAKE_C_FLAGS} ${SCUMMVM_OPTIMIZATION} ${SCUMMVM_ASSERT_FLAGS} -DESP_PLATFORM=1"
		make -j libs
	BUILD_BYPRODUCTS ${LIBS}
	INSTALL_COMMAND ""
	USES_TERMINAL_CONFIGURE TRUE
	USES_TERMINAL_BUILD TRUE
	)

target_link_libraries(${COMPONENT_LIB} INTERFACE ${LIBS} scummvm_lib)

add_prebuilt_library(scummvm_lib ${LIBS} PRIV_REQUIRES espressif__zlib georgik__ogg espressif__libpng)

add_dependencies(scummvm_lib scummvm_build)
