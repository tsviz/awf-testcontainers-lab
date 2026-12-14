#!/usr/bin/env bash
set -euo pipefail

base="${RUNNER_TEMP:?}/awf-experiment"
case "${1:?Expected prepare, start, or stop}" in
  prepare)
    mkdir -p "$base/seed"
    cd "$base"
    sudo apt-get update -qq
    sudo apt-get install -y --no-install-recommends \
      qemu-system-x86 qemu-utils genisoimage acl socat
    test -c /dev/kvm
    sudo setfacl -m "u:$(id -u):rw" /dev/kvm
    curl --proto '=https' --proto-redir '=https' -fsSLo base.img \
      https://cloud-images.ubuntu.com/noble/20261017/noble-server-cloudimg-amd64.img
    curl --proto '=https' --proto-redir '=https' -fsSLo seed/docker.tgz \
      https://download.docker.com/linux/static/stable/x86_64/docker-29.10.2.tgz
    sha256sum --check <<'HASHES'
04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94  base.img
6813af07af22b513006ef8c5a06ce9de8e19342274fdd300999ebd11ef5501d9  seed/docker.tgz
HASHES
    nginx=docker.io/library/nginx@sha256:fce2b71d84902b403d4049ba71a7d04131a6f22e9d3229bca6bbd9e9bb367b3e
    ryuk=docker.io/testcontainers/ryuk@sha256:9f74979cb9d95b5dd3f695e567cd5cd1806a006895d80fa9002a9e68f607f495
    ryuk_tag=testcontainers/ryuk:0.13.0
    if [[ "${GUEST_PROFILE:-baseline}" == agent ]]; then
      ryuk=docker.io/testcontainers/ryuk@sha256:f0456560ea5b4acdbed0da0efc33b5f9dd6bc1e59f2337106826dcb5b0b0e981
      ryuk_tag=testcontainers/ryuk:0.14.0
    elif [[ "${GUEST_PROFILE:-baseline}" != baseline ]]; then
      echo "::error::Unknown guest profile: $GUEST_PROFILE"
      exit 1
    fi
    alpine=docker.io/library/alpine@sha256:9db2934886712d877c932e07249c75a59e6ca27adfbccc05261987a17bef2d63
    postgres=docker.io/library/postgres@sha256:5d522d0586817f1c679d9ae2c1952fc2989fefe65d48738982b48501c558f6ee
    for image in "$nginx" "$ryuk" "$alpine"; do docker pull -q "$image"; done
    docker tag "$nginx" nginx:alpine
    docker tag "$ryuk" "$ryuk_tag"
    docker tag "$alpine" route-alpine:3.22
    images=(nginx:alpine "$ryuk_tag" route-alpine:3.22)
    if [[ "${SCENARIO:?}" == postgres ]]; then
      docker pull -q "$postgres"
      docker tag "$postgres" route-postgres:16-alpine
      images+=(route-postgres:16-alpine)
    elif [[ "$SCENARIO" != http ]]; then
      echo "::error::Unknown scenario: $SCENARIO"
      exit 1
    fi
    if [[ "${KAFKA_SERVICE:-false}" == true ]]; then
      kafka=docker.io/confluentinc/confluent-local@sha256:0c9f56f0667d4d8a9623eba04b731f8d79675dbda9b6bf40086557ae2487306e
      docker pull -q "$kafka"
      docker tag "$kafka" confluentinc/confluent-local:7.8.0
      images+=(confluentinc/confluent-local:7.8.0)
    fi
    docker save "${images[@]}" > seed/images.tar
    cp "$GITHUB_WORKSPACE/upstream/awf-probe/guest-user-data.yaml" seed/user-data
    ruby -rpsych - seed/user-data <<'RUBY'
config = Psych.load_file(ARGV.fetch(0))
bootstrap = config.fetch("write_files").find do |entry|
  entry.fetch("path") == "/usr/local/sbin/start-guest-docker"
end
content = bootstrap.fetch("content")
serial_redirect = "exec > /dev/ttyS0 2>&1\n"
abort "Unexpected guest serial redirection" unless content.scan(serial_redirect).length == 1
content.sub!(serial_redirect, "")
original = "set -euo pipefail\n"
abort "Unexpected guest bootstrap header" unless content.scan(original).length == 1
content.sub!(original, <<~'BASH')
  set -euo pipefail
  guest_bootstrap_failed() {
    bootstrap_exit="$1"
    trap - ERR
    printf 'GUEST_BOOTSTRAP_FAILED exit=%s line=%s command=%s\n' "$bootstrap_exit" "$2" "$3"
    printf 'GUEST_DOCKER_LOG_TAIL (last 80 lines, if available)\n'
    tail -n 80 /var/log/guest-docker.log 2>/dev/null || true
    exit "$bootstrap_exit"
  }
  trap 'guest_bootstrap_failed "$?" "$LINENO" "$BASH_COMMAND"' ERR
  PS4='+GUEST_BOOTSTRAP line=${LINENO}: '
  set -x
BASH
File.write(ARGV.fetch(0), "#cloud-config\n" + Psych.dump(config))
RUBY
    cat >> seed/user-data <<'CONTROL'
bootcmd:
  - printf 'SYNTHETIC-GUEST-CONTROL\n' > /root/.awf-guest-control
CONTROL
    printf 'instance-id: synthetic-guest\nlocal-hostname: synthetic-guest\n' \
      > seed/meta-data
    genisoimage -quiet -rock -volid cidata -output seed.iso seed
    qemu-img create -f qcow2 -F qcow2 -b "$PWD/base.img" guest.qcow2 12G
    ;;
  start)
    cd "$base"
    forwards="hostfwd=tcp:172.17.0.1:12375-:2375"
    for port in $(seq 40000 40019); do
      forwards+=",hostfwd=tcp:172.17.0.1:${port}-:${port}"
    done
    qemu-system-x86_64 -accel kvm -cpu host -smp 2 -m 3072 \
      -drive file=guest.qcow2,format=qcow2,if=virtio -cdrom seed.iso \
      -nic "user,model=virtio-net-pci,restrict=on,${forwards},guestfwd=tcp:10.0.2.100:3128-cmd:socat - TCP:172.30.0.10:3128" \
      -display none -serial file:serial.log -monitor none \
      -pidfile guest.pid -daemonize
    timeout 300 bash -c \
      'until grep -q GUEST_DOCKER_READY serial.log; do sleep 3; done'
    timeout 120 bash -c \
      'until curl -sf -m 5 http://172.17.0.1:12375/_ping; do sleep 3; done'
    ;;
  stop)
    if [[ -f "$base/guest.pid" ]]; then
      pid="$(cat "$base/guest.pid")"
      [[ "$pid" =~ ^[0-9]+$ ]]
      if kill -0 "$pid" 2>/dev/null; then
        kill "$pid"
        for _ in $(seq 1 30); do
          if ! kill -0 "$pid" 2>/dev/null; then break; fi
          sleep 1
        done
        if kill -0 "$pid" 2>/dev/null; then
          echo "::error::Guest process did not stop"
          exit 1
        fi
      fi
    fi
    ;;
  *)
    echo "::error::Expected prepare, start, or stop"
    exit 1
    ;;
esac
