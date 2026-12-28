# Where Buildroot runs. While it builds GLib's descriptions for Python, tools of
# the build machine load the new system's libraries. So the build machine's C
# library must be at least as new as the toolchain's, 2.43.
FROM ubuntu:26.04
RUN apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends \
  bash bc binutils bzip2 ca-certificates cpio curl diffutils file findutils g++ gcc git gzip libc6-dev \
  make patch perl python3 rsync sed tar unzip wget xz-utils > /dev/null && ldd --version | head -1
