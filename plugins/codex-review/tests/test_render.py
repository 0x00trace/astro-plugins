"""Tests for render.js, the script that renders /code-review's reviewer prompt for Codex."""
import json
import os
import subprocess
import tempfile
import unittest

RENDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'skills', 'codex-review', 'render.js')


def render(*args, cwd=None):
    out = subprocess.run(['node', RENDER, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def git(cwd, *args):
    subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
                        'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'})


class PullRequestTarget(unittest.TestCase):
    def test_github_url_gets_the_pull_request_diff(self):
        prompt = render('--model', 'gpt-6.2-sol', '--level', 'medium',
                        '--target', 'https://github.com/owner/repo/pull/42')['codexPrompt']
        self.assertIn('gh pr diff', prompt)

    def test_number_gets_the_pull_request_diff(self):
        prompt = render('--model', 'gpt-6.2-sol', '--level', 'medium', '--target', '42')['codexPrompt']
        self.assertIn('gh pr diff', prompt)


class MaxFindings(unittest.TestCase):
    def test_whole_number_is_used(self):
        r = render('--model', 'gpt-6.2-astra', '--level', 'medium', '--max-findings', '3')
        self.assertEqual(r['notice'], '')
        self.assertIn('≤3 findings', r['codexPrompt'])

    def test_non_whole_numbers_are_ignored(self):
        for value in ('Infinity', '2.5', '-1', 'abc'):
            with self.subTest(value=value):
                r = render('--model', 'gpt-6.2-astra', '--level', 'medium', '--max-findings', value)
                self.assertIn('was ignored', r['notice'])
                self.assertNotIn(f'≤{value} findings', r['codexPrompt'])


class FinderBudget(unittest.TestCase):
    """The terra high recipe sizes its finder fleet from the diff it will review."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        up = os.path.join(cls.tmp.name, 'up')
        cls.work = os.path.join(cls.tmp.name, 'work')
        git(cls.tmp.name, 'init', '-q', '-b', 'main', up)
        git(up, 'commit', '-q', '--allow-empty', '-m', 'init')
        git(cls.tmp.name, 'clone', '-q', up, cls.work)
        with open(os.path.join(cls.work, 'big.txt'), 'w') as f:
            f.write(''.join(f'{i}\n' for i in range(1000)))
        git(cls.work, 'add', 'big.txt')
        git(cls.work, 'commit', '-q', '-m', 'big')
        with open(os.path.join(cls.work, 'small.txt'), 'w') as f:
            f.write('x\n')
        git(cls.work, 'add', 'small.txt')
        git(cls.work, 'commit', '-q', '-m', 'small')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def prompt(self, *target):
        return render('--model', 'gpt-6.2-terra', '--level', 'high', *target, cwd=self.work)['codexPrompt']

    def test_no_target_counts_the_unpushed_commits(self):
        self.assertIn('about 1001 lines', self.prompt())

    def test_range_target_counts_that_range(self):
        self.assertIn('This diff is about 1 lines', self.prompt('--target', 'HEAD~1..HEAD'))

    def test_pull_request_target_gets_no_checkout_size(self):
        self.assertNotIn('lines. Spawn about', self.prompt('--target', '42'))


if __name__ == '__main__':
    unittest.main()
