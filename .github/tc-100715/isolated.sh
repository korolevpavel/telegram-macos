set -euo pipefail
umask 077
ulimit -c 0
folder=$1
name=$2
limit=$3
shift 3
uid=$(id -u)
gid=$(id -g)
test "$uid" -ne 0
test "$gid" -ne 0
mkdir "$folder/$name" "$folder"/{sample,home,run,cache,config,state,data,tmp}
cat >"$folder/dbus.conf" <<'XML'
<busconfig>
  <type>session</type>
  <listen>unix:tmpdir=/tmp</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
    <deny send_destination="org.freedesktop.secrets"/>
  </policy>
</busconfig>
XML
extra=()
build="$PWD/packages/TelegramHost/.build"
test_binary=false
for directory in "$build"/{x86_64-unknown-linux-gnu/debug,x86_64-linux-gnu/debug,out/Products/{Debug,Debug-linux,Debug-linux-x86_64}}; do
  if [[ $1 == "$directory/TelegramHostPackageTests.xctest" ]]; then
    test_binary=true
  elif [[ $1 == /usr/bin/python3 && $# == 7 && ( $name == stress-base-downloads || $name == stress-tip-downloads ) && $7 == "$directory/TelegramHostPackageTests.xctest" ]]; then
    extra+=("SEED_LIBRARY_PATH=$PWD/core-xprojects/calls/build/x64/lib:$PWD/packages/Loom/Devkit/gpui/target/release:$PWD/rust/app/build")
  fi
done
if [[ $1 == swift && ( $2 == test || $2 == build || $2 == package ) || $test_binary == true ]]; then
  calls="$PWD/core-xprojects/calls/build/x64"
  host="$PWD/packages/Loom/Devkit/gpui/target/release"
  native="$TELEGRAM_ENGINE/native/target/release"
  for file in "$host/libloom_gpui.so" "$native/libclient_native.a" "$calls/lib/libcall_engine.so" "$PWD/rust/app/build/libloom_bridge.a"; do
    if [[ ! -s "$file" ]]; then
      echo isolation=missing-file
      exit 66
    fi
  done
  extra=("PATH=$(dirname "$(command -v swift)"):/usr/bin:/bin" "TELEGRAM_ENGINE=$TELEGRAM_ENGINE"
         "CLIENT_CALLS_LIBRARY=$calls/lib" "VOICE_OPUS_LIBRARY=$calls" "CLIENT_NATIVE_LIBRARY=$native"
         "LOOM_HOST_LIBRARY=$host" "LD_LIBRARY_PATH=$calls/lib:$host:$PWD/rust/app/build"
         CARGO_NET_OFFLINE=true)
  if [[ $name == *-ChatListUI || $name == *-AppWiring || $name == *-TelegramCoreBackend ]]; then
    extra+=(TELEGRAM_RUST_STANDALONE=1)
  fi
elif [[ $name == stress-base-scroll || $name == stress-tip-scroll ]]; then
  extra+=(TG_OFFLINE_SEED_CHATS=400)
fi
exec sudo -n /usr/bin/unshare --net -- /usr/bin/setpriv --reuid="$uid" --regid="$gid" --clear-groups --no-new-privs --bounding-set=-all --inh-caps=-all --ambient-caps=-all -- \
  /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME="$folder/home" TMPDIR="$folder/tmp" TG_ISOLATED_PROFILE="$name" \
  XDG_RUNTIME_DIR="$folder/run" XDG_CACHE_HOME="$folder/cache" XDG_CONFIG_HOME="$folder/config" \
  XDG_STATE_HOME="$folder/state" XDG_DATA_HOME="$folder/data" DBUS_SYSTEM_BUS_ADDRESS="unix:path=$folder/no-system-bus" \
  "${extra[@]}" /bin/bash -c '
    set -euo pipefail
    test "$EUID" -ne 0
    grep -Eq "^NoNewPrivs:[[:space:]]+1$" /proc/self/status
    grep -Eq "^CapEff:[[:space:]]+0+$" /proc/self/status
    grep -Eq "^CapBnd:[[:space:]]+0+$" /proc/self/status
    readarray -t interfaces < /proc/net/dev
    [[ ${#interfaces[@]} -eq 3 && ${interfaces[2]} =~ ^[[:space:]]*lo: ]]
    echo isolation=ready
    limit=$1
    shift
    exec timeout --kill-after=10s "$limit" xvfb-run -a -s "-screen 0 1280x900x24 -nolisten tcp" dbus-run-session "$@"
  ' sample "$limit" --config-file="$folder/dbus.conf" -- "$@" </dev/null
