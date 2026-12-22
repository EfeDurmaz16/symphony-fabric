#!/bin/sh
set -eu
src=${1:?Pass a local Fabric git checkout}
dest=${2:-runs/stop}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git -C "$src" archive 999f581977f3aab5b46e304df4e2b45d86588bc7 > "$work/src.tar"
tar -xf "$work/src.tar" -C "$work"
mkdir -p "$work/crates/fabric-journal/examples" "$(dirname "$dest")"
cp bench/confirmed_stop.rs "$work/crates/fabric-journal/examples/"
cargo build --locked --manifest-path "$work/Cargo.toml" --target-dir "$work/target" -p fabric-journal --example confirmed_stop
cp "$work/target/debug/examples/confirmed_stop" "$dest"
