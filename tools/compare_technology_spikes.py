"""Compare DEV-001 Windows/Linux reports without granting release approval."""
import argparse
import json
from pathlib import Path
import re
import sys

from technology_spike import POSITION_PROBES

DEPENDENCIES = ('pyslang', 'jsonschema', 'PyYAML', 'pypdf')
CHECKS = ('loopback snapshot', 'health: root served', 'occupied port rejected',
          'restart preserves snapshot', 'restart reuses released port',
          'stopped server releases port', 'focused source position probes')


def compare(windows, linux):
    problems = []
    for label, report, expected_os in (('windows', windows, 'Windows'), ('linux', linux, 'Linux')):
        if (not isinstance(report, dict) or not isinstance(report.get('environment'), dict)
                or not isinstance(report['environment'].get('dependencies'), dict)
                or any(not isinstance(v, dict) for v in report['environment']['dependencies'].values())
                or not isinstance(report.get('checks'), list)
                or any(not isinstance(c, dict) for c in report['checks'])):
            problems.append(label + ': invalid report structure')
            continue
        env = report.get('environment', {})
        if env.get('os') != expected_os:
            problems.append(label + ': unexpected OS')
        for key in ('codeSha256', 'fixtureSha256'):
            if not re.fullmatch(r'[0-9a-f]{64}', str(report.get(key, ''))):
                problems.append(label + ': invalid ' + key)
        if report.get('passed') is not True:
            problems.append(label + ': report failed')
        deps = env.get('dependencies', {})
        if any(not deps.get(name, {}).get('version') for name in DEPENDENCIES):
            problems.append(label + ': missing dependency version')
        checks = report.get('checks', [])
        if not isinstance(checks, list) or [c.get('name') for c in checks] != list(CHECKS):
            problems.append(label + ': unexpected checks')
            continue
        if any(c.get('passed') is not True for c in checks):
            problems.append(label + ': failed check')
        by_name = {check['name']: check for check in checks}
        if any(by_name[name].get('status') != 200 for name in
               ('loopback snapshot', 'restart preserves snapshot')):
            problems.append(label + ': snapshot status')
        port_code = by_name['occupied port rejected'].get('exitCode')
        if type(port_code) is not int or port_code == 0:
            problems.append(label + ': port conflict not rejected')
        probe = by_name['focused source position probes']
        if (probe.get('exitCode') != 0 or probe.get('skipped') is not False
                or probe.get('workingDirectory') != 'tests'
                or probe.get('command') != ['python', '-B', '-m', 'unittest', *POSITION_PROBES]
                or not isinstance(probe.get('output'), str)
                or not re.search(r'Ran ' + str(len(POSITION_PROBES)) + r' tests?\b', probe['output'])):
            problems.append(label + ': position probes incomplete')
    if not isinstance(windows, dict) or not isinstance(linux, dict):
        return dict(matched=False, problems=problems, approval='not_reviewed',
                    scope='DEV-001 focused startup and source positions')
    for key in ('codeSha256', 'fixtureSha256'):
        if windows.get(key) != linux.get(key):
            problems.append(key + ': mismatch')
    for name in DEPENDENCIES:
        def version(report):
            env = report.get('environment')
            deps = env.get('dependencies') if isinstance(env, dict) else None
            dep = deps.get(name) if isinstance(deps, dict) else None
            return dep.get('version') if isinstance(dep, dict) else None
        if version(windows) != version(linux):
            problems.append(name + ': version mismatch')
    return dict(matched=not problems, problems=problems,
                approval='not_reviewed', scope='DEV-001 focused startup and source positions')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('windows', type=Path)
    parser.add_argument('linux', type=Path)
    args = parser.parse_args()
    result = compare(json.loads(args.windows.read_text('utf8')), json.loads(args.linux.read_text('utf8')))
    print(json.dumps(result, indent=2))
    return 0 if result['matched'] else 1


if __name__ == '__main__':
    sys.exit(main())
