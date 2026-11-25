"""Test Fish yay/pacin/search AUR routing without touching the network or packages."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


FISH_DIR = Path(__file__).resolve().parents[1]
WRAPPER = FISH_DIR / "functions/yay.fish"
IPV4 = "192.0.2.10"
IPV6 = "2001:db8::10"


class YayAurNetworkTests(unittest.TestCase):
    def run_fish(self, code, **overrides):
        """Run Fish code with mocked yay, getent, and curl on PATH.

        FIXTURE_IPV4/FIXTURE_IPV6 control DNS answers, FIXTURE_CURL_OK lists the
        address families (e.g. "46") whose TLS probe succeeds, and the mock yay
        prints the environment it observed as JSON. Returns the completed process
        plus the list of curl probe invocations.
        """
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            probe_log = root / "curl.log"
            mock_yay = root / "yay"
            mock_yay.write_text(f"#!{sys.executable}\n" + r'''
import json, os, subprocess, sys
def config(*args):
    return subprocess.run(['git', 'config', *args], capture_output=True, text=True).stdout.strip()
print(json.dumps({
    'args': sys.argv[1:],
    'count': os.environ.get('GIT_CONFIG_COUNT'),
    'godebug': os.environ.get('GODEBUG'),
    'aur': config('--get-urlmatch', 'http.curloptResolve', 'https://aur.archlinux.org/t3code-nightly-bin.git'),
    'other': config('--get-urlmatch', 'http.curloptResolve', 'https://example.test/repo.git'),
    'preserved': config('--get', 'fixture.preserved'),
    'ssl': config('--type=bool', '--get-urlmatch', 'http.sslVerify', 'https://aur.archlinux.org/t3code-nightly-bin.git'),
}))
sys.exit(int(os.environ.get('FIXTURE_EXIT', '0')))
''')
            mock_yay.chmod(0o700)
            mock_getent = root / "getent"
            mock_getent.write_text("#!/bin/sh\n" + r'''
test "$2" = aur.archlinux.org || exit 99
case "$1" in
    ahostsv4) address=$FIXTURE_IPV4 ;;
    ahostsv6) address=$FIXTURE_IPV6 ;;
    *) exit 99 ;;
esac
test -n "$address" || exit 2
printf '%s STREAM aur.archlinux.org\n' "$address"
''')
            mock_getent.chmod(0o700)
            mock_curl = root / "curl"
            mock_curl.write_text("#!/bin/sh\n" + r'''
printf '%s\n' "$*" >> "$FIXTURE_CURL_LOG"
case " $* " in
    *" -4 "*) family=4 ;;
    *" -6 "*) family=6 ;;
    *) exit 99 ;;
esac
case "$FIXTURE_CURL_OK" in
    *"$family"*) exit 0 ;;
    *) exit 35 ;;
esac
''')
            mock_curl.chmod(0o700)
            env = dict(os.environ, HOME=temp, PATH=temp + os.pathsep + os.environ['PATH'],
                       FIXTURE_IPV4=IPV4, FIXTURE_IPV6=IPV6, FIXTURE_CURL_OK='46',
                       FIXTURE_CURL_LOG=str(probe_log), GIT_CONFIG_NOSYSTEM='1')
            for name in list(env):
                if name.startswith('GIT_CONFIG_') and name != 'GIT_CONFIG_NOSYSTEM':
                    del env[name]
            env.pop('GIT_SSL_NO_VERIFY', None)
            env.pop('GODEBUG', None)
            env.update(overrides)
            harness = root / "harness.fish"
            harness.write_text(
                f"source {WRAPPER}\n"
                f"source {FISH_DIR / 'conf.d/02-aliases.fish'}\n"
                f"source {FISH_DIR / 'functions/pac.fish'}\n" + code)
            result = subprocess.run(['fish', '--no-config', str(harness)], env=env,
                                    capture_output=True, text=True, timeout=5)
            probes = probe_log.read_text().splitlines() if probe_log.exists() else []
            return result, probes

    def test_wrappers_keep_arguments_and_scope_to_aur(self):
        cases = (
            ("yay -S", ['-S', 't3code-nightly-bin', 'arg with spaces']),
            ("pacin", ['-S', 't3code-nightly-bin', 'arg with spaces']),
            ("search", ['-Ss', 't3code-nightly-bin', 'arg with spaces']),
            ("pac sea", ['-Ss', 't3code-nightly-bin', 'arg with spaces']),
        )
        for command, args in cases:
            for families, address, resolver in (
                ('46', IPV4, 'cgo'),
                ('6', f'[{IPV6}]', 'go'),
            ):
                with self.subTest(command=command, families=families):
                    result, _ = self.run_fish(
                        f"{command} t3code-nightly-bin 'arg with spaces'\n",
                        FIXTURE_CURL_OK=families)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    data = json.loads(result.stdout)
                    self.assertEqual(data['args'], args)
                    self.assertEqual(data['aur'], f'aur.archlinux.org:443:{address}')
                    self.assertEqual(data['godebug'], f'netdns={resolver}')
                    self.assertEqual(data['other'], '')
                    self.assertEqual(data['ssl'], '')  # Git's default verification remains enabled.

    def test_ipv4_is_preferred_when_both_families_work(self):
        result, probes = self.run_fish('yay -S fixture\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(probes), 1)
        self.assertIn(f'--resolve aur.archlinux.org:443:{IPV4}', probes[0])
        self.assertIn('--max-time 3', probes[0])

    def test_falls_back_to_ipv6_when_ipv4_tls_fails(self):
        result, probes = self.run_fish('yay -Ss fixture\n', FIXTURE_CURL_OK='6')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(probes), 2)
        self.assertIn(f'--resolve aur.archlinux.org:443:[{IPV6}]', probes[1])
        data = json.loads(result.stdout)
        self.assertEqual(data['aur'], f'aur.archlinux.org:443:[{IPV6}]')
        self.assertEqual(data['godebug'], 'netdns=go')
        self.assertEqual(result.stderr, '')

    def test_missing_ipv4_dns_skips_its_probe(self):
        result, probes = self.run_fish('yay -S fixture\n', FIXTURE_IPV4='')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(probes), 1)
        self.assertTrue(probes[0].startswith('-6 '), probes[0])
        self.assertEqual(json.loads(result.stdout)['aur'], f'aur.archlinux.org:443:[{IPV6}]')

    def test_existing_godebug_is_extended(self):
        result, _ = self.run_fish('yay -S fixture\n', GODEBUG='http2debug=1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['godebug'], 'http2debug=1,netdns=cgo')

    def test_configuration_is_preserved_and_restored(self):
        result, _ = self.run_fish("yay -S fixture\nprintf 'PARENT=%s %s\\n' $GIT_CONFIG_COUNT \"$GODEBUG\"\n",
            GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='fixture.preserved', GIT_CONFIG_VALUE_0='keep-me')
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout.splitlines()[0])
        self.assertEqual(data['count'], '2')
        self.assertEqual(data['preserved'], 'keep-me')
        self.assertIn('PARENT=1 \n', result.stdout)

    def test_dns_is_refreshed_for_every_call(self):
        result, _ = self.run_fish("yay -S first\nset -gx FIXTURE_IPV4 192.0.2.20\nyay -S second\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        first, second = map(json.loads, result.stdout.splitlines())
        self.assertEqual(first['aur'], f'aur.archlinux.org:443:{IPV4}')
        self.assertEqual(second['aur'], 'aur.archlinux.org:443:192.0.2.20')
        self.assertEqual(first['count'], '1')
        self.assertEqual(second['count'], '1')

    def test_unreachable_or_invalid_dns_uses_existing_settings(self):
        cases = (
            dict(FIXTURE_CURL_OK=''),
            dict(FIXTURE_IPV4='', FIXTURE_IPV6=''),
            dict(FIXTURE_IPV4='invalid-address', FIXTURE_IPV6='also-invalid'),
        )
        for overrides in cases:
            with self.subTest(**overrides):
                result, _ = self.run_fish('yay -S fixture\n', **overrides)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('using existing network settings', result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual(data['aur'], '')
                self.assertIsNone(data['godebug'])

    def test_yay_exit_status_is_preserved(self):
        result, _ = self.run_fish('yay -S fixture\n', FIXTURE_EXIT='23')
        self.assertEqual(result.returncode, 23, result.stderr)


if __name__ == '__main__':
    unittest.main()
