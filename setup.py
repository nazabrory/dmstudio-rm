from setuptools import setup

def readme():
    with open('README.md') as f:
        return f.read()

exec(open('dmstudio/version.py').read())

version = __version__


setup(name='dmstudio-rm',
      version=version,
      description='Python module for Datamine Studio RM scripting with AI agent capabilities',
      url='https://github.com/nazabrory/dmstudio-rm',
      download_url='https://github.com/nazabrory/dmstudio-rm/archive/' + version + '.tar.gz',
      license='GPL-3.0',
      packages=['dmstudio', 'dmstudio.macro'],
      include_package_data=True,
      package_data={'': ['LICENSE.txt', 'README.md'], 'dmstudio': ['agent_rules.md']},
      zip_safe=False)
