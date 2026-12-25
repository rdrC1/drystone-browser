# Settings for all build steps. Load it with: . scripts/environment.sh <work folder>
export DEPOT_TOOLS_UPDATE=0
export PATH="$1/depot_tools:$PATH"
unset JAVA_TOOL_OPTIONS _JAVA_OPTIONS

# Chromium uses compiler modules, which ccache only supports with these two settings.
export CCACHE_DEPEND=1
export CCACHE_SLOPPINESS=modules,time_macros
# Files compiled in one folder are also good for another: Chromium keeps paths out of them.
export CCACHE_NOHASHDIR=1
export CCACHE_DIR="$1/ccache"
# No limit: ccache must not throw away finished work.
export CCACHE_MAXSIZE=0
