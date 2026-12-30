set -euo pipefail
umask 077
ulimit -c 0
folder=$1
duration=$2
locale=$3
mode=$4
shift 4
uid=$(id -u)
gid=$(id -g)
test "$uid" -ne 0 || exit 64
test "$gid" -ne 0 || exit 64
[[ $duration =~ ^[1-9][0-9]*$ ]] || exit 64
case "$locale" in C.UTF-8|en_GB.UTF-8|ru_RU.UTF-8) ;; *) exit 64 ;; esac
scratch="$RUNNER_TEMP/v6"
engine="$RUNNER_TEMP/TelegramEngine"
build="$scratch/chatcore"
mkdir "$folder"/{home,run,cache,config,state,data,tmp}
extra=()
case "$mode" in
  native|bridge|build)
    test "$#" -eq 0 || exit 64
    libraries="$engine/native/target/release"
    extra=("TELEGRAM_ENGINE=$engine" "CLIENT_NATIVE_LIBRARY=$libraries" TELEGRAM_RUST_STANDALONE=1
           "RUSTUP_HOME=$scratch/rustup" "CARGO_HOME=$scratch/cargo" RUSTUP_TOOLCHAIN=1.100.0
           CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_NET_OFFLINE=true)
    if [[ $mode == native ]]; then
      cd "$engine/native"
      set -- cargo build --release --jobs 4 --locked --offline --target-dir "$PWD/target"
    elif [[ $mode == bridge ]]; then
      set -- bash rust/app/build.sh
    else
      test -s "$libraries/libclient_native.a" || exit 66
      test -s "$PWD/rust/app/build/libloom_bridge.a" || exit 66
      set -- swift build --build-tests --package-path packages/ChatCore --scratch-path "$build" --manifest-cache none \
        --configuration debug --jobs 4 -Xswiftc -DDEBUG -Xswiftc -use-ld=lld \
        -Xlinker -z -Xlinker nostart-stop-gc -Xlinker -lfreetype -Xlinker -lfontconfig \
        -Xlinker "-L$PWD/rust/app/build" -Xlinker -lloom_bridge
    fi
    tools="$(dirname "$(command -v swift)"):$(dirname "$(command -v cargo)"):/usr/local/bin:/usr/bin:/bin"
    ;;
  tests)
    (( $# == 1 || $# == 2 )) || exit 64
    valid=false
    for directory in "$build"/{x86_64-unknown-linux-gnu/debug,x86_64-linux-gnu/debug,out/Products/{Debug,Debug-linux,Debug-linux-x86_64}}; do
      if [[ $1 == "$directory/ChatCorePackageTests.xctest" ]]; then valid=true; fi
    done
    [[ $valid == true && -x $1 && -f $1 && $(realpath -e "$1") == "$1" ]] || exit 64
    if (( $# == 2 )); then
      case "$2" in
        --list-tests|ChatCoreTests.ChatPresentationDocumentTests/testDatesAreWrittenInTheRegionOfTheSystem) ;;
        ChatMessageRulesTests.ChatMessageFactsTests/testADateIsReadInTheTimeOfTheReader) ;;
        ChatMessageRulesTests.ChatMessageFactsTests/testADateOfAScheduledMessageDependsOnWhereItIsShown) ;;
        *) exit 64 ;;
      esac
    fi
    tools=/usr/bin:/bin
    ;;
  *) exit 64 ;;
esac
exec sudo -n /usr/bin/unshare --net -- /usr/bin/setpriv --reuid="$uid" --regid="$gid" --clear-groups --no-new-privs --bounding-set=-all --inh-caps=-all --ambient-caps=-all -- \
  /usr/bin/env -i PATH="$tools" LANG="$locale" TZ=UTC HOME="$folder/home" TMPDIR="$folder/tmp" TG_ISOLATED_PROFILE="chatcore-${folder##*/}" \
  XDG_RUNTIME_DIR="$folder/run" XDG_CACHE_HOME="$folder/cache" XDG_CONFIG_HOME="$folder/config" \
  XDG_STATE_HOME="$folder/state" XDG_DATA_HOME="$folder/data" DBUS_SYSTEM_BUS_ADDRESS="unix:path=$folder/no-system-bus" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=$folder/no-session-bus" GIT_NO_LAZY_FETCH=1 "${extra[@]}" /bin/bash -c '
    set -euo pipefail
    test "$EUID" -ne 0 || exit 77
    grep -Eq "^NoNewPrivs:[[:space:]]+1$" /proc/self/status || exit 77
    grep -Eq "^CapEff:[[:space:]]+0+$" /proc/self/status || exit 77
    grep -Eq "^CapBnd:[[:space:]]+0+$" /proc/self/status || exit 77
    readarray -t interfaces < /proc/net/dev
    [[ ${#interfaces[@]} -eq 3 && ${interfaces[2]} =~ ^[[:space:]]*lo: ]] || exit 77
    echo isolation=ready
    limit=$1
    shift
    exec timeout --kill-after=10s "$limit" "$@"
  ' chatcore "$duration" "$@" </dev/null
