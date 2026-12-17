import os
import shutil
from setuptools import setup
from setuptools.command.build_py import build_py as _build_py


class build_py(_build_py):
    '''Bundle canonical .agents/skills/dmstudio into wheel build output without duplicating in git.'''

    def run(self):
        super().run()
        if getattr(self, 'editable_mode', False):
            return
        repo_root = os.path.dirname(os.path.abspath(__file__))
        skill_src = os.path.join(repo_root, '.agents', 'skills', 'dmstudio')
        if os.path.isdir(skill_src):
            skill_dst = os.path.join(self.build_lib, 'dmstudio', '_bundled_skill')
            if os.path.exists(skill_dst):
                shutil.rmtree(skill_dst)
            shutil.copytree(skill_src, skill_dst)


def readme():
    with open('README.md') as f:
        return f.read()


exec(open('dmstudio/version.py').read())

version = __version__


setup(
    name='dmstudio-rm',
    version=version,
    description='Python module for Datamine Studio RM scripting with AI agent capabilities',
    url='https://github.com/nazabrory/dmstudio-rm',
    download_url='https://github.com/nazabrory/dmstudio-rm/archive/' + version + '.tar.gz',
    license='GPL-3.0',
    packages=['dmstudio', 'dmstudio.macro'],
    include_package_data=True,
    package_data={'': ['LICENSE.txt', 'README.md']},
    cmdclass={'build_py': build_py},
    zip_safe=False,
)
