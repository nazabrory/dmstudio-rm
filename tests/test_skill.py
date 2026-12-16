import os
import shutil
import subprocess
import sys
import tempfile
import unittest


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestSkillResolution(unittest.TestCase):

    def test_skill_module_has_zero_com_imports(self):
        env = os.environ.copy()
        env['PYTHONPATH'] = _PROJECT_ROOT
        proc = subprocess.run(
            [
                sys.executable,
                '-c',
                (
                    "import sys; import dmstudio.skill; "
                    "assert 'win32com' not in sys.modules; "
                    "assert 'dmstudio.initialize' not in sys.modules; "
                    "assert 'dmstudio.dm_io' not in sys.modules"
                ),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f'COM isolation failed.\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}',
        )

    def test_reads_canonical_skill_and_all_four_references(self):
        from dmstudio.skill import (
            REFERENCE_TOPICS,
            get_server_instructions,
            get_skill_source_dir,
            read_reference_markdown,
            read_skill_markdown,
        )

        source_dir = get_skill_source_dir()
        self.assertTrue(os.path.isfile(os.path.join(source_dir, 'SKILL.md')))

        skill_md = read_skill_markdown()
        self.assertIn('name: dmstudio', skill_md)
        self.assertIn('Environment Readiness Gate', skill_md)
        self.assertIn('Pure `.mac`', skill_md)
        self.assertIn('Hybrid', skill_md)
        self.assertIn('Pure Python/COM', skill_md)
        self.assertIn('lint_macro', skill_md)

        self.assertEqual(
            set(REFERENCE_TOPICS),
            {'mac-syntax', 'hybrid-handoff', 'com-notebooks', 'extra-syntax'},
        )
        for topic in REFERENCE_TOPICS:
            ref_text = read_reference_markdown(topic)
            self.assertGreater(len(ref_text.strip()), 50)

        with self.assertRaises(ValueError):
            read_reference_markdown('unknown-topic')

        instructions = get_server_instructions()
        self.assertIn('.mac', instructions)
        self.assertIn('build_macro', instructions)
        self.assertIn('lint_macro', instructions)
        self.assertIn('assess_workflow_mode', instructions)
        self.assertIn('resource://dmstudio/skill', instructions)

    def test_resolves_bundled_wheel_skill_without_repo_agents_dir(self):
        from dmstudio.skill import get_skill_source_dir, read_reference_markdown, read_skill_markdown

        tmp_root = tempfile.mkdtemp()
        try:
            fake_pkg = os.path.join(tmp_root, 'site-packages', 'dmstudio')
            bundled = os.path.join(fake_pkg, '_bundled_skill')
            refs_dir = os.path.join(bundled, 'references')
            os.makedirs(refs_dir, exist_ok=True)
            with open(os.path.join(bundled, 'SKILL.md'), 'w', encoding='utf-8') as f:
                f.write('---\nname: dmstudio\n---\n# Bundled Skill\n')
            with open(os.path.join(refs_dir, 'mac-syntax.md'), 'w', encoding='utf-8') as f:
                f.write('# Bundled Mac Syntax\n')

            resolved = get_skill_source_dir(package_dir=fake_pkg)
            self.assertEqual(os.path.abspath(resolved), os.path.abspath(bundled))
            self.assertIn('# Bundled Skill', read_skill_markdown(package_dir=fake_pkg))
            self.assertIn('# Bundled Mac Syntax', read_reference_markdown('mac-syntax', package_dir=fake_pkg))
        finally:
            if os.path.exists(tmp_root):
                shutil.rmtree(tmp_root)


class TestSkillInstaller(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        if os.path.exists(self.tmp_dir):
            shutil.rmtree(self.tmp_dir)

    def _assert_skill_tree_installed(self, skill_dir):
        self.assertTrue(os.path.isfile(os.path.join(skill_dir, 'SKILL.md')))
        for topic in ('mac-syntax', 'hybrid-handoff', 'com-notebooks', 'extra-syntax'):
            ref_path = os.path.join(skill_dir, 'references', f'{topic}.md')
            self.assertTrue(os.path.isfile(ref_path), f'Missing reference file: {ref_path}')

    def test_install_skill_targets_and_bootstrap_delegation(self):
        from dmstudio import install_agent_skills as top_install
        from dmstudio.bootstrap import install_agent_skills
        from dmstudio.skill import install_skill

        self.assertIs(top_install, install_agent_skills)

        # 1. Antigravity / project-local default via bootstrap.install_agent_skills
        installed_md = install_agent_skills(target_dir=self.tmp_dir)
        expected_ag_dir = os.path.join(self.tmp_dir, '.agents', 'skills', 'dmstudio')
        self.assertEqual(os.path.abspath(installed_md), os.path.abspath(os.path.join(expected_ag_dir, 'SKILL.md')))
        self._assert_skill_tree_installed(expected_ag_dir)
        self.assertFalse(os.path.exists(os.path.join(self.tmp_dir, '.agents', 'skills', 'dmstudio-rules')))

        # 2. Claude Code and Cursor targets
        res_claude = install_skill(target='claude', target_dir=self.tmp_dir)
        expected_claude_dir = os.path.join(self.tmp_dir, '.claude', 'skills', 'dmstudio')
        self.assertEqual(os.path.abspath(res_claude['skill_dir']), os.path.abspath(expected_claude_dir))
        self._assert_skill_tree_installed(expected_claude_dir)

        res_cursor = install_skill(target='cursor', target_dir=self.tmp_dir)
        expected_cursor_dir = os.path.join(self.tmp_dir, '.cursor', 'skills', 'dmstudio')
        self.assertEqual(os.path.abspath(res_cursor['skill_dir']), os.path.abspath(expected_cursor_dir))
        self._assert_skill_tree_installed(expected_cursor_dir)

        # 3. Unknown target raises ValueError
        with self.assertRaises(ValueError):
            install_skill(target='invalid-ide', target_dir=self.tmp_dir)

    def test_install_skill_cli_and_global_dir_and_same_dir_safety(self):
        from dmstudio.skill import get_skill_source_dir, install_skill

        # 1. CLI --install --target all --target-dir <tmp>
        env = os.environ.copy()
        env['PYTHONPATH'] = _PROJECT_ROOT
        proc = subprocess.run(
            [
                sys.executable,
                '-m',
                'dmstudio.skill',
                '--install',
                '--target',
                'all',
                '--target-dir',
                self.tmp_dir,
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f'CLI failed:\n{proc.stdout}\n{proc.stderr}')
        self._assert_skill_tree_installed(os.path.join(self.tmp_dir, '.agents', 'skills', 'dmstudio'))
        self._assert_skill_tree_installed(os.path.join(self.tmp_dir, '.claude', 'skills', 'dmstudio'))
        self._assert_skill_tree_installed(os.path.join(self.tmp_dir, '.cursor', 'skills', 'dmstudio'))

        # 2. --global installs into user home (mocked via HOME / USERPROFILE)
        home_dir = os.path.join(self.tmp_dir, 'fake_home')
        os.makedirs(home_dir, exist_ok=True)
        env_home = env.copy()
        env_home['HOME'] = home_dir
        env_home['USERPROFILE'] = home_dir
        proc_global = subprocess.run(
            [
                sys.executable,
                '-m',
                'dmstudio.skill',
                '--install',
                '--target',
                'claude',
                '--global',
            ],
            env=env_home,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_global.returncode, 0, f'CLI --global failed:\n{proc_global.stdout}\n{proc_global.stderr}')
        self._assert_skill_tree_installed(os.path.join(home_dir, '.claude', 'skills', 'dmstudio'))

        # 3. Same-directory safety (e.g. installing into repo root itself does not raise SameFileError)
        source_dir = get_skill_source_dir()
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(source_dir)))
        if os.path.abspath(source_dir) == os.path.abspath(os.path.join(repo_root, '.agents', 'skills', 'dmstudio')):
            res_same = install_skill(target='antigravity', target_dir=repo_root)
            self.assertEqual(os.path.abspath(res_same['skill_dir']), os.path.abspath(source_dir))


if __name__ == '__main__':
    unittest.main()
