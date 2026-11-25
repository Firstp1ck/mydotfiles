"""Exercise yaf's AUR download and yay handoff without network or package changes."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


FISH_DIR = Path(__file__).resolve().parents[1]
MOCK_COMMAND = r'''
import gzip
import json
import os
from pathlib import Path
import sys

tool = Path(sys.argv[0]).name
args = sys.argv[1:]
event = {'command': tool, 'args': args}
if tool == 'fzf':
    event['input'] = sys.stdin.read().splitlines()
with open(os.environ['MOCK_LOG'], 'a') as log:
    log.write(json.dumps(event) + '\n')

if tool == 'getent':
    address = {'ahostsv4': '192.0.2.10', 'ahostsv6': '2001:db8::10'}[args[0]]
    print(f'{address} STREAM aur.archlinux.org')
elif tool == 'curl':
    family = '6' if '-6' in args else '4'
    if args[-1] == 'https://aur.archlinux.org/packages.gz':
        # A failed transfer may still emit data; yaf must discard that attempt.
        if family not in os.environ['MOCK_LIST_FAMILIES']:
            sys.stdout.buffer.write(gzip.compress(b'partial-package\n'))
            sys.exit(35)
        if family in os.environ.get('MOCK_BAD_GZIP', ''):
            sys.stdout.buffer.write(b'not a gzip archive')
        else:
            sys.stdout.buffer.write(gzip.compress(b'aur-demo\nshared-demo\n'))
    elif args[-1] == 'https://aur.archlinux.org/':
        sys.exit(0 if family in os.environ['MOCK_LIST_FAMILIES'] else 35)
    else:
        sys.exit(99)
elif tool == 'pacman':
    assert args == ['-Slq'], args
    exit_code = int(os.environ['MOCK_PACMAN_EXIT'])
    if exit_code:
        sys.exit(exit_code)
    print('repo-demo\nshared-demo')
elif tool == 'fzf':
    sys.stdout.write(os.environ['MOCK_SELECTION'])
    sys.exit(int(os.environ['MOCK_FZF_EXIT']))
elif tool == 'yay':
    print(json.dumps({'args': args, 'godebug': os.environ.get('GODEBUG'),
                      'aur': os.environ.get('GIT_CONFIG_VALUE_0')}))
    sys.exit(int(os.environ['MOCK_YAY_EXIT']))
else:
    sys.exit(99)
'''


class YafAurNetworkTests(unittest.TestCase):
    def run_yaf(self, **overrides):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            log_path = root / 'commands.jsonl'
            for name in ('curl', 'getent', 'pacman', 'fzf', 'yay'):
                mock = root / name
                mock.write_text(f'#!{sys.executable}\n' + MOCK_COMMAND)
                mock.chmod(0o700)
            env = dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp,
                       PATH=temp + os.pathsep + os.environ['PATH'],
                       MOCK_LOG=str(log_path), MOCK_LIST_FAMILIES='46',
                       MOCK_SELECTION='aur-demo\nrepo-demo\n', MOCK_PACMAN_EXIT='0',
                       MOCK_FZF_EXIT='0', MOCK_YAY_EXIT='0')
            for name in list(env):
                if name.startswith('GIT_CONFIG_') or name in ('GODEBUG', 'GIT_SSL_NO_VERIFY', 'MOCK_BAD_GZIP'):
                    del env[name]
            env.update(overrides)
            code = '\n'.join([
                f"source {shlex.quote(str(FISH_DIR / 'functions/yay.fish'))}",
                f"source {shlex.quote(str(FISH_DIR / 'functions/yaf.fish'))}",
                'yaf',
            ])
            result = subprocess.run(['fish', '--no-config', '-c', code], env=env,
                                    capture_output=True, text=True, timeout=10)
            events = [json.loads(line) for line in log_path.read_text().splitlines()]
            return result, events

    def download_families(self, events):
        return [event['args'][0] for event in events if event['command'] == 'curl'
                and event['args'][-1] == 'https://aur.archlinux.org/packages.gz']

    def test_ipv4_list_is_sorted_and_selection_uses_yay_wrapper(self):
        result, events = self.run_yaf()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.download_families(events), ['-4'])
        fzf = next(event for event in events if event['command'] == 'fzf')
        self.assertEqual(fzf['input'], ['aur-demo', 'repo-demo', 'shared-demo'])
        self.assertIn('fish -c', fzf['args'])
        self.assertIn('yay -Sii {}', fzf['args'])
        data = json.loads(result.stdout)
        self.assertEqual(data['args'], ['-S', 'aur-demo', 'repo-demo'])
        self.assertEqual(data['godebug'], 'netdns=cgo')
        self.assertEqual(data['aur'], 'aur.archlinux.org:443:192.0.2.10')
        for event in events:
            if event['command'] == 'curl':
                self.assertNotIn('--insecure', event['args'])
                self.assertNotIn('-k', event['args'])
                self.assertIn('--max-time', event['args'])

    def test_ipv6_fallback_discards_failed_ipv4_output(self):
        result, events = self.run_yaf(MOCK_LIST_FAMILIES='6')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertEqual(self.download_families(events), ['-4', '-6'])
        fzf = next(event for event in events if event['command'] == 'fzf')
        self.assertNotIn('partial-package', fzf['input'])
        data = json.loads(result.stdout)
        self.assertEqual(data['godebug'], 'netdns=go')
        self.assertEqual(data['aur'], 'aur.archlinux.org:443:[2001:db8::10]')

    def test_invalid_gzip_retries_other_family(self):
        result, events = self.run_yaf(MOCK_BAD_GZIP='4')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.download_families(events), ['-4', '-6'])

    def test_both_families_fail_before_package_commands(self):
        for overrides in ({'MOCK_LIST_FAMILIES': ''}, {'MOCK_BAD_GZIP': '46'}):
            with self.subTest(**overrides):
                result, events = self.run_yaf(**overrides)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('Failed to download the AUR package list', result.stderr)
                self.assertEqual(self.download_families(events), ['-4', '-6'])
                self.assertFalse(any(event['command'] in ('pacman', 'fzf', 'yay') for event in events))

    def test_pacman_failure_stops_before_selection(self):
        result, events = self.run_yaf(MOCK_PACMAN_EXIT='17')
        self.assertEqual(result.returncode, 17, result.stderr)
        self.assertFalse(any(event['command'] in ('fzf', 'yay') for event in events))

    def test_cancelled_selection_does_not_install(self):
        result, events = self.run_yaf(MOCK_FZF_EXIT='130', MOCK_SELECTION='')
        self.assertEqual(result.returncode, 130, result.stderr)
        self.assertFalse(any(event['command'] == 'yay' for event in events))

    def test_empty_selection_does_not_install(self):
        result, events = self.run_yaf(MOCK_SELECTION='')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(event['command'] == 'yay' for event in events))

    def test_install_exit_status_is_preserved(self):
        result, _ = self.run_yaf(MOCK_YAY_EXIT='23')
        self.assertEqual(result.returncode, 23, result.stderr)


if __name__ == '__main__':
    unittest.main()
