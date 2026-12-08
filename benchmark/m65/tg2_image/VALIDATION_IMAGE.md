# S29 validation image

The S29 tests can explicitly select the Linux arm64 validation rebuild. The frozen universe and archived benchmark image continue to identify `sha256:98559f41e4c63683d1154253ebe09050264d35e42a8bbb3b15b2e52bea21bf44`. The rebuild has its own Docker config ID, `sha256:56dbd9df034801984dcd42180992985a1e5fa6d9905aaf2e7c659d69dd7236a8`.

The rebuild used the historical [recipe and staged context](../../../docs/specs/p11-tg2-integration-image.md) from stack commit `1dfa4ddf59fcaa5db165f4d2eae51311f38f53b8` and clean corpus commit `7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f`. The staged context SHA-256 was `c662d46e8e087e79e79e750b83bafaf5145bda9e1f119a4031b61ce672e22efb`. The scratch build substituted the available local base config `sha256:5adaefa5d0340334b87fb6f2e54ddd677c128af9b6f2e72c384649c6f625acf5` for the historical `FROM` and recorded the substitution in the image's `tg2.validation_base` label. [IMAGE_ID](IMAGE_ID) and the original Dockerfile retain the historical build inputs.

## Artifact

The private artifact URL is pending publication. Obtain `tg2-grader-56dbd9df-linux-arm64.tar.zst` from the release owner. Its size is **1505730924 bytes** and its SHA-256 is **04a702481ff74bce1d7a50dc7b439860fd6ced012105e0b9913cb8b4386e1697**. Run these commands in Bash from the download directory.

```bash
set -euo pipefail
archive=tg2-grader-56dbd9df-linux-arm64.tar.zst
tg2_validation_id=sha256:56dbd9df034801984dcd42180992985a1e5fa6d9905aaf2e7c659d69dd7236a8
test "$(wc -c < "$archive" | tr -d '[:space:]')" = 1505730924
printf '%s  %s\n' 04a702481ff74bce1d7a50dc7b439860fd6ced012105e0b9913cb8b4386e1697 "$archive" | shasum -a 256 -c -
zstd -dc "$archive" | docker load
test "$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$tg2_validation_id")" = "$tg2_validation_id linux/arm64"
docker image inspect --format '{{json .Config.Labels}}' "$tg2_validation_id"
```

The labels should identify `tg2.version=m65-v1`, the corpus commit, the context SHA-256 and the validation base above. The archive carries tag `tg2-grader:p11-5adaefa5`. The gate uses the full ID.

## S29 qualification

Use the stack test environment with Docker, the pinned clean corpus, an isolated `STACK_WORKDIR` outside `TMPDIR`, and the host toolchains including JDK 17 and the gate's compatible CMake. Set `POLYGLOT_DIR` to the corpus and run from `benchmark/`.

```bash
export MLX_STACK_TG2_TEST_IMAGE=sha256:56dbd9df034801984dcd42180992985a1e5fa6d9905aaf2e7c659d69dd7236a8
python -m pytest -ra --log-cli-level=INFO -o junit_logging=log --junitxml=s29-grader.junit.xml \
  bench/tests/s29c_frozen/test_s29c_t1_docker.py bench/tests/test_s29c_impl_local_run.py
python m65/tg2_image/acceptance.py "$POLYGLOT_DIR"
```

Run the suites serially because the grader checks for active resources from other grades. Qualification requires all 28 S29 cases to pass with zero skips and all 15 offline reference cases to pass. Retain both logs and the JUnit report. The pytest log and JUnit report record the execution ID returned by the production grader. The offline report logs the selected image with the acceptance verdict.

On November 27, 2026, the exact 28 historical cases passed with zero skips. All 15 offline reference cases passed (264 leaves), and 127 compatibility tests passed. Sixteen parsed grades recorded the qualified image ID. Unpacking the archive into an empty OCI layout verified all 21 layer digests and filesystem IDs. Loading it into the existing Docker engine returned that same image ID. Both the base and candidate read the original universe. Strict regeneration reports the same pre-existing difference between the historical and current freezer sources. [Qualification receipt](validation-image-receipt.json)
