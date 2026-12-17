'''
dmstudio.bootstrap
------------------

Bootstrapping utility to download tutorials and sample datasets.
'''
import os
import shutil
import tempfile
import urllib.request
import zipfile


VALID_TUTORIAL_INCLUDES = ('all', 'macros', 'notebooks')


def _should_extract_tutorial(rel_path: str, include: str) -> bool:
    '''Return True if a relative path under tutorials/ matches the include filter.'''
    norm_rel = rel_path.replace('\\', '/').lstrip('/')
    if not norm_rel:
        return False
    is_macro_entry = norm_rel == 'macros' or norm_rel.startswith('macros/')
    if include == 'macros':
        return is_macro_entry
    if include == 'notebooks':
        return not is_macro_entry
    return True


def download_tutorials(target_dir, include='all'):
    '''
    download_tutorials
    ------------------

    Download the latest tutorials and sample datasets from the GitHub repository
    and extract them into the specified target directory.

    Parameters:
    -----------
    target_dir: str
        Absolute or relative path to the folder where the "tutorials" directory
        should be created.
    include: str, optional
        Subset of tutorials to extract:
        - ``'all'`` (default): extract everything under ``tutorials/``
          (classic ``macros/``, COM ``collections/``, ``workflows/``,
          ``test_sandbox/``, and ``Database/``).
        - ``'macros'``: extract only ``tutorials/macros/`` (lightweight offline
          classic ``.mac`` and Hybrid examples, without the 200 MB ``Database/``
          or COM notebooks).
        - ``'notebooks'``: extract existing COM ``collections/``, ``workflows/``,
          ``test_sandbox/``, and ``Database/`` without ``tutorials/macros/``.

    Returns:
    --------
    str
        Absolute path to the extracted ``tutorials`` directory.
    '''
    if not isinstance(include, str):
        valid = ', '.join(repr(v) for v in VALID_TUTORIAL_INCLUDES)
        raise ValueError(f'Invalid include filter {include!r}. Expected one of: {valid}.')
    include_norm = include.strip().lower()
    if include_norm not in VALID_TUTORIAL_INCLUDES:
        valid = ', '.join(repr(v) for v in VALID_TUTORIAL_INCLUDES)
        raise ValueError(f'Invalid include filter {include!r}. Expected one of: {valid}.')

    # 1. Validate target directory
    target_dir = os.path.abspath(target_dir)
    tutorials_dir = os.path.join(target_dir, 'tutorials')
    os.makedirs(target_dir, exist_ok=True)

    url = 'https://github.com/nazabrory/dmstudio-rm/archive/refs/heads/master.zip'
    fallback_url = 'https://github.com/nazabrory/dmstudio-rm/archive/refs/heads/main.zip'

    # 2. Create temporary file
    with tempfile.NamedTemporaryFile(delete=False, suffix='.zip') as tmp_file:
        tmp_path = tmp_file.name

    try:
        # Download the zip
        try:
            print('Downloading tutorials from {}...'.format(url))
            urllib.request.urlretrieve(url, tmp_path)
        except Exception:
            print('Failed to download from default branch. Trying fallback: {}...'.format(fallback_url))
            urllib.request.urlretrieve(fallback_url, tmp_path)

        # 3. Extract the tutorials folder
        print('Extracting tutorials (include={!r})...'.format(include_norm))
        with zipfile.ZipFile(tmp_path, 'r') as zip_ref:
            # Find the top level directory name inside the zip (typically 'dmstudio-main')
            top_dir = None
            for name in zip_ref.namelist():
                if name.endswith('/tutorials/'):
                    top_dir = name.split('/')[0]
                    break

            if not top_dir:
                # Try fallback: look for any 'tutorials/' entry
                for name in zip_ref.namelist():
                    if 'tutorials/' in name:
                        top_dir = name.split('/')[0]
                        break

            if not top_dir:
                raise RuntimeError('Could not find \'tutorials\' folder in the downloaded zip archive.')

            # Extract only files in the tutorials folder matching include filter
            tutorials_prefix = '{}/tutorials/'.format(top_dir)
            extracted_count = 0
            for member in zip_ref.infolist():
                if member.filename.startswith(tutorials_prefix) and not member.is_dir():
                    rel_path = member.filename[len(tutorials_prefix):]
                    if not _should_extract_tutorial(rel_path, include_norm):
                        continue

                    parts = [p for p in rel_path.replace('\\', '/').split('/') if p and p != '.']
                    if not parts or any(p == '..' for p in parts):
                        continue

                    out_path = os.path.join(tutorials_dir, *parts)

                    # Ensure parent dir exists
                    os.makedirs(os.path.dirname(out_path), exist_ok=True)

                    # Write file
                    with zip_ref.open(member) as source, open(out_path, 'wb') as target:
                        shutil.copyfileobj(source, target)
                    extracted_count += 1

        print('Successfully extracted {} tutorial files to: {}'.format(
            extracted_count, tutorials_dir
        ))
        return tutorials_dir

    finally:
        # Clean up temporary file
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def install_agent_skills(target_dir=None, target='antigravity', global_install=False):
    '''
    install_agent_skills
    --------------------

    Install the unified ``dmstudio`` AI agent skill (``SKILL.md`` and
    progressive-disclosure ``references/*.md``) into the specified project or
    global directory (default: ``.agents/skills/dmstudio/``).

    Parameters:
    -----------
    target_dir: str, optional
        Absolute or relative path to the project directory. If omitted,
        the current working directory is used.
    target: str, optional
        Target harness convention: ``'antigravity'`` (default), ``'claude'``,
        ``'cursor'``, or ``'all'``.
    global_install: bool, optional
        If True, install under the user home directory instead of ``target_dir``.

    Returns:
    --------
    str
        Path to the installed ``SKILL.md`` file.
    '''
    from dmstudio.skill import install_skill

    result = install_skill(
        target=target,
        target_dir=target_dir,
        global_install=global_install,
    )
    skill_md = result['skill_md']
    print('Successfully installed AI agent skill to: {}'.format(skill_md))
    return skill_md

