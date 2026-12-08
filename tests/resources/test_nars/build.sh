#!/bin/sh
# Rebuilds the multi-version controller service test NARs in this directory.
# Needs javac and jar from JDK 21 or later on the PATH.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
API_JAR=${NIFI_API_JAR:-$HOME/.m2/repository/org/apache/nifi/nifi-api/2.0.0/nifi-api-2.0.0.jar}
SRC=$HERE/src
BUILD=$HERE/build
rm -rf "$BUILD"
for VERSION in 1.0.0 1.0.1; do
  WORK=$BUILD/work-$VERSION
  mkdir -p "$WORK/classes/META-INF/services" "$WORK/nar/META-INF/bundled-dependencies"
  javac --release 21 -cp "$API_JAR" -d "$WORK/classes" "$SRC"/*.java
  printf 'nipyapi.test.MultiVersionTestService\n' \
    > "$WORK/classes/META-INF/services/org.apache.nifi.controller.ControllerService"
  (cd "$WORK/classes" && jar --create --file "$WORK/nar/META-INF/bundled-dependencies/nipyapi-test-service-$VERSION.jar" .)
  printf 'Manifest-Version: 1.0\nNar-Group: nipyapi.test\nNar-Id: nipyapi-test-service-nar\nNar-Version: %s\n' "$VERSION" > "$WORK/MANIFEST.MF"
  (cd "$WORK/nar" && jar --create --file "$HERE/nipyapi-test-service-nar-$VERSION.nar" --manifest "$WORK/MANIFEST.MF" .)
done
rm -rf "$BUILD"
ls -la "$HERE"/*.nar
