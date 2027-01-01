# Test NARs

`nipyapi-test-service-nar-1.0.0.nar` and `nipyapi-test-service-nar-1.0.1.nar`
each install the same controller service type, `nipyapi.test.MultiVersionTestService`,
at a different bundle version. Tests use them (via the `fix_multi_version_service`
fixture) to cover type lookups and bundle selection when several versions of one
controller service type are installed. NiFi ships no such pair, and Python NARs
only provide processors.

The service does nothing; it has one optional property, `Greeting`.

## Rebuilding

Run `./build.sh`. It needs `javac` and `jar` from JDK 21 or later on the PATH
(`nifi-api` 2.0.0 is class version 65) and the `nifi-api` 2.0.0 jar, for example
from `mvn dependency:get -Dartifact=org.apache.nifi:nifi-api:2.0.0`. Set
`NIFI_API_JAR` to use a jar from another location.
