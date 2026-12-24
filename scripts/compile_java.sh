#!/bin/sh
# Compiles app/java into <apktool dir>/classes.dex
# usage: ANDROID_JAR=/path/android.jar scripts/compile_java.sh <apktool dir>
set -e
out=$(mktemp -d)
javac --release 8 -classpath "$ANDROID_JAR" -d "$out" app/java/com/sekironative/port/*.java
dalvik-exchange --dex --min-sdk-version=26 --output="$1/classes.dex" "$out"
rm -r "$out"
