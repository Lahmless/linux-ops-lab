# Copyright (c) 2026 Jong Seo Im. All rights reserved.
# 빈 서버 역할을 하는 이미지. systemd, SSH, Python(Ansible이 씀)과 sudo만 넣는다.
FROM rockylinux/rockylinux:10-ubi-init@sha256:e47ab3dd92e7795f5f12a8a250fa204ebfbca345b1feb6e6ddd2f8ecd6f38dac
# 패키지를 10.3 저장소로 묶고, 기본 이미지가 나온 뒤의 보안 업데이트를 적용한다
RUN echo 10.3 > /etc/dnf/vars/releasever \
 && dnf -y -q upgrade --setopt=install_weak_deps=False \
 && dnf -y -q install --setopt=install_weak_deps=False openssh-server sudo python3 \
 && dnf clean all \
 && rm -f /etc/ssh/ssh_host_* \
 && systemctl enable sshd
COPY --chmod=755 opslab-enroll /usr/local/sbin/opslab-enroll
