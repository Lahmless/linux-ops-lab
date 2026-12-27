# Copyright (c) 2026 Jong Seo Im. All rights reserved.
"""명령으로만 다룰 수 있는 상태를 맞추는 Ansible 모듈.

test가 0이면 이미 맞는 상태다. 아니면 apply를 실행하고 test로 다시 확인한다.
기본 command 모듈은 --check에서 건너뛰어 달라진 설정을 놓치므로 따로 만들었다.
"""
from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(
        argument_spec={"test": {"type": "str", "required": True}, "apply": {"type": "str", "required": True}},
        supports_check_mode=True,
    )

    def run(script):
        # sudo의 기본 경로에는 /usr/local이 없다
        script = "export PATH=/usr/local/sbin:/usr/local/bin:$PATH\n" + script
        return module.run_command(["/bin/bash", "-Eeuo", "pipefail", "-c", script])

    if run(module.params["test"])[0] == 0:
        module.exit_json(changed=False)
    if module.check_mode:
        module.exit_json(changed=True)
    code, out, err = run(module.params["apply"])
    if code != 0:
        module.fail_json(msg="apply가 실패했습니다.", rc=code, stdout=out[-2000:], stderr=err[-2000:])
    code, out, err = run(module.params["test"])
    if code != 0:
        module.fail_json(msg="apply 뒤에도 원하는 상태가 아닙니다.", rc=code, stdout=out[-2000:], stderr=err[-2000:])
    module.exit_json(changed=True)


if __name__ == "__main__":
    main()
