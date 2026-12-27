#!/bin/bash
# Copyright (c) 2026 Jong Seo Im. All rights reserved.
# ops에서 네 서버를 설정한다. 인자는 ansible-playbook에 그대로 넘긴다(--check, --tags 등).
set -Eeuo pipefail
export ANSIBLE_CONFIG=/srv/repo/ansible/ansible.cfg LC_ALL=C.UTF-8
python3 /srv/repo/ansible/check_access.py
# 배포와 자동 점검이 겹치지 않게 한다
exec flock -w 900 /run/opslab-deploy.lock ansible-playbook /srv/repo/ansible/site.yml "$@"
