# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this file,
# You can obtain one at http://mozilla.org/MPL/2.0/.

"""Builds Omaha and packages the files that installers.gni needs.

The result is an archive called BraveUpdate-<version>.zip. It is written to the
current directory, or to --output_dir if given. Its contents are meant to be
passed to the templates in installers.gni as prebuilt_dir. Apps can then make
their installers without building Omaha from source.
"""

from argparse import ArgumentParser
from os import makedirs
from os.path import abspath, dirname, join
from re import search
from shutil import copyfile, make_archive, rmtree, which
from subprocess import check_call
from tempfile import mkdtemp

import os
import re
import subprocess
import sys

_OMAHA_DIR = dirname(abspath(__file__))


def main():
  args = _parse_args()
  staging_dir = mkdtemp()
  try:
    standalone_dir = _create_empty_standalone_dir(staging_dir)
    _build(standalone_dir)
    archive_dir = join(staging_dir, 'archive')
    makedirs(archive_dir)
    _copy_files_to_archive_dir(archive_dir)
    _build_certificate_tag(join(archive_dir, 'certificate_tag.exe'))
    archive_name = 'BraveUpdate-%s' % _read_omaha_version()
    base_name = join(args.output_dir, archive_name)
    result = make_archive(base_name, 'zip', archive_dir)
  finally:
    rmtree(staging_dir)
  print(result)
  return 0


def _parse_args():
  parser = ArgumentParser(description=__doc__.splitlines()[0])
  parser.add_argument(
      '--output_dir', default='.', help='where to write the archive'
  )
  return parser.parse_args()


def _create_empty_standalone_dir(parent_dir):
  # Makes Omaha's build skip offline installers; they are made in a separate
  # step, by installers.gni.
  result = join(parent_dir, 'standalone')
  makedirs(join(result, 'manifests'))
  open(join(result, 'standalone_installers.txt'), 'w').close()
  return result


def _build(standalone_installers_dir):
  key_pfx_path = os.environ.get('KEY_PFX_PATH', '')
  authenticode_password = os.environ.get('AUTHENTICODE_PASSWORD', '')
  authenticode_hash = os.environ.get('AUTHENTICODE_HASH', '')

  command = [
      join(_OMAHA_DIR, 'omaha', 'hammer.bat'), 'MODE=opt-win', '--all',
      '--standalone_installers_dir=' + standalone_installers_dir
  ]
  if key_pfx_path:
    command.append('--authenticode_file=' + key_pfx_path)
    command.append('--sha2_authenticode_file=' + key_pfx_path)
  if authenticode_password:
    command.append('--authenticode_password=' + authenticode_password)
    command.append('--sha2_authenticode_password=' + authenticode_password)
  if authenticode_hash:
    command.append('--authenticode_hash=' + authenticode_hash)
    command.append('--sha2_authenticode_hash=' + authenticode_hash)
    # Our certs identified by hash are always in the machine store:
    command.append('--use_authenticode_machine_store')

  # Pick signtool.exe from PATH. This in particular ensures that we use the same
  # signtool as Chromium, which is 64 bit and thus has access to the same certs.
  env = dict(os.environ)
  signtool_path = which('signtool.exe')
  assert signtool_path, 'signtool.exe is expected to be on PATH'
  env['OMAHA_SIGNTOOL_SDK_DIR'] = dirname(signtool_path)

  check_call(
      command,
      cwd=join(_OMAHA_DIR, 'omaha'),
      stderr=subprocess.STDOUT,
      env=env,
  )


def _copy_files_to_archive_dir(target_dir):
  out_dir = join(_OMAHA_DIR, 'omaha', 'scons-out', 'opt-win')
  obj_dir = join(out_dir, 'obj')
  files = {
      'ApplyTag.exe': join(obj_dir, 'tools', 'ApplyTag', 'ApplyTag.exe'),
      'BraveUpdateSetup.exe': join(out_dir, 'staging', 'BraveUpdateSetup.exe'),
      'bcj2.exe': join(obj_dir, 'mi_exe_stub', 'x86_encoder', 'bcj2.exe'),
      'installers.manifest': join(
          _OMAHA_DIR, 'omaha', 'installers', 'installers.manifest'
      ),
      'lzma.exe': join(_OMAHA_DIR, 'third_party', 'lzma', 'files', 'lzma.exe'),
      'mi_exe_stub.exe': join(obj_dir, 'mi_exe_stub', 'mi_exe_stub.exe'),
      'OmahaTestCert.pfx': join(
          _OMAHA_DIR, 'omaha', 'data', 'OmahaTestCert.pfx'
      ),
      # The online installer's payload consists of exactly the files that
      # offline installers need, too.
      'payload.tar': join(obj_dir, 'installers', 'payload.tar'),
  }
  for name, path in files.items():
    copyfile(path, join(target_dir, name))


def _build_certificate_tag(target):
  go = 'go'
  goroot = os.environ.get('GOROOT')
  if goroot:
    go = join(goroot, 'bin', 'go.exe')
  source = join(_OMAHA_DIR, 'common', 'certificate_tag', 'certificate_tag.go')
  check_call([go, 'build', '-o', target, source])


def _read_omaha_version():
  with open(join(_OMAHA_DIR, 'omaha', 'VERSION')) as f:
    contents = f.read()
  parts = []
  for part in ('major', 'minor', 'build', 'patch'):
    pattern = r'^version_%s\s*=\s*(\d+)' % part
    parts.append(search(pattern, contents, re.MULTILINE).group(1))
  result = '.'.join(parts)
  return result


if __name__ == '__main__':
  sys.exit(main())
