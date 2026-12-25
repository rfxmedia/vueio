# Third-party software in Vueio

Vueio release images include third-party operating-system packages, language
libraries, media codecs, and the bundled English transcription model. Those
components remain governed by their own licenses.

Each GitHub release includes architecture-specific SPDX SBOMs for the engine
and UI images. The SBOMs record the package versions for that immutable release.
Package URLs identify their source ecosystems. For the FFmpeg build, use the
exact source archive and build recipe described below.

The images retain the license material supplied by their package distributors:

- UI JavaScript notices are available at `/THIRD_PARTY_NOTICES.txt` in every
  running Vueio installation and at the same path inside the UI image.
- Python package licenses remain in each package's `.dist-info/licenses`
  directory inside the engine image.
- Debian package copyright and license files remain under `/usr/share/doc`
  inside the engine image.
- Alpine package licenses remain under `/usr/share/licenses` inside the UI
  image.
- The Moonshine model license is stored beside the model as
  `/app/moonshine-models/MOONSHINE_LICENSE.txt` in the engine image.
- FFmpeg is built from its unmodified, checksum-pinned upstream release.
  Its exact source archive, license files, build configuration, and NVIDIA
  codec-header notice are in `/usr/share/doc/ffmpeg` in the engine image.
  `backend/Dockerfile` contains the build recipe. The installed `ffmpeg`
  package records the upstream version and the Vueio packaging revision.

For distributor-supplied packages, use the package URL and version recorded in
the SBOM to find the corresponding source. These source archives are maintained
by the package ecosystems used to build the release:

- Debian source packages: <https://sources.debian.org/>
- Alpine package sources: <https://gitlab.alpinelinux.org/alpine/aports>
- Python source distributions: <https://pypi.org/>
- npm package sources: <https://www.npmjs.com/>

These directions are published beside every binary release so recipients can
locate the source matching the exact component version they received.

## FFmpeg build

The engine uses [FFmpeg 9.0.1](https://ffmpeg.org/releases/ffmpeg-9.0.1.tar.xz).
The SHA-256 digest is
`cf38e0e28c7e5605942c4a77755349b0145804a397af37eb1fb4c77cb237f635`.
This build enables GPL codecs. FFmpeg remains a separate executable; its
license does not replace the Vueio application license. Debian supplies the
external codec libraries and NVIDIA headers. Their notices identify the
matching source packages.

The build retains file decoders, CPU encoding, NVIDIA NVENC/NVDEC, and VA-API.
It does not include desktop playback, camera capture, or optional broadcast
services. Vueio does not use those features. CPU processing remains the default.

## 3D review

The browser viewer uses the pinned Three.js package (MIT). Its bundled Draco
and Basis Universal decoders (Apache-2.0) and Meshoptimizer decoder (MIT) are
served locally. The UI notice generator includes their licenses from
`frontend/scripts/model-decoder-notices.txt`.

The engine builds `vueio-model-preview` from `backend/app/model_decoder` using
Alembic 1.8.12 (BSD-3-Clause), Mapbox earcut 2.2.4 (ISC), Imath (BSD-3-Clause),
and zlib (Zlib). The upstream archive URLs and SHA-256 hashes are pinned in
CMakeLists.txt. The decoder is installed as a Debian package with upstream
versions in its package metadata. Alembic and earcut notices are retained in
`/usr/share/doc/vueio-model-preview`; Imath and zlib retain Debian's notices.
No Blender runtime, HDRI photographs, or third-party 3D models are bundled.

## MCP Code Mode sandbox

The `/api/mcp` server uses `pydantic-monty` 1.7.0 (`pydantic-monty`,
`pydantic-monty-client`, and `pydantic-monty-runtime`) to run agent-authored
Python inside an isolated Rust interpreter with no host filesystem, network, or
environment access. `pydantic-monty` and `pydantic-monty-client` are licensed
under MIT; `pydantic-monty-runtime` is licensed under MIT, Python-2.0.1, and
Apache-2.0. Their licenses are retained in their `.dist-info` directories inside
the engine image.
