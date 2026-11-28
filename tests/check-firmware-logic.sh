#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
cjson_dir=${CJSON_DIR:-firmware/managed_components/espressif__cjson/cJSON}
if [ ! -f "$cjson_dir/cJSON.c" ]; then
    echo "Build firmware first, or set CJSON_DIR to the cJSON 1.7.19 source." >&2
    exit 1
fi

mkdir -p .tooling/test-build
build=.tooling/test-build
"${CC:-cc}" -c "$cjson_dir/cJSON.c" -o "$build/cjson.o"
"${CXX:-c++}" -std=c++23 -Wall -Wextra -Werror -I firmware/main \
    tests/sequence_test.cpp -o "$build/sequence"
"$build/sequence"
"${CXX:-c++}" -std=c++23 -Wall -Wextra -Werror -I firmware/main \
    tests/mhxx_route_test.cpp -o "$build/mhxx_route"
"$build/mhxx_route"
"${CXX:-c++}" -std=c++23 -Wall -Wextra -Werror -I firmware/main -I "$cjson_dir" \
    tests/protocol_test.cpp firmware/main/protocol.cpp "$build/cjson.o" -o "$build/protocol"
"$build/protocol"
echo "Sequence and protocol tests passed."
