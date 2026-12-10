# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this file,
# You can obtain one at http://mozilla.org/MPL/2.0/.

"""Builds an unsigned offline installer from prebuilt Omaha binaries.

An offline installer is Omaha's installer with an app's installer bundled, so
nothing needs to be downloaded. It is assembled the same way Omaha's own build
does it: a meta-installer stub with a compressed tarball of Omaha's files, the
app's installer and an update response as a resource. The prebuilt binaries
come from build_omaha.py.
"""

from argparse import ArgumentParser
from hashlib import sha256
from os.path import abspath, basename, dirname, getsize, join
from shutil import copyfile
from string import Template
from subprocess import check_call
from tarfile import TarFile
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

import ctypes
import sys
import tarfile

# Must match the resource that Omaha's mi_exe_stub loads its payload from.
_PAYLOAD_RESOURCE_TYPE = 'B'
_PAYLOAD_RESOURCE_ID = 102

_RT_MANIFEST = 24
_LANG_NEUTRAL = 0

_MANIFEST_TEMPLATE = join(dirname(abspath(__file__)), 'manifest_template.gup')


def main():
  args = _parse_args()
  with TemporaryDirectory() as work_dir:
    # Omaha finds the bundled installer by the app GUID in its extension.
    installer = join(
        work_dir, basename(args.app_installer) + '.' + args.app_guid
    )
    copyfile(args.app_installer, installer)

    manifest = join(work_dir, 'OfflineManifest.gup')
    _write_offline_manifest(
        args.app_guid,
        args.app_version,
        args.app_installer,
        args.app_installer_args,
        manifest,
    )

    payload = _create_payload(
        args.prebuilt_dir, [installer, manifest], work_dir
    )

    copyfile(join(args.prebuilt_dir, 'mi_exe_stub.exe'), args.output)
    _add_resources(
        args.output, payload, join(args.prebuilt_dir, 'installers.manifest')
    )
  return 0


def _parse_args():
  parser = ArgumentParser(description=__doc__.splitlines()[0])
  for name in (
      'prebuilt_dir',
      'app_installer',
      'app_guid',
      'app_version',
      'output',
  ):
    parser.add_argument(name)
  # A flag because the arguments usually start with dashes.
  parser.add_argument('--app_installer_args', default='')
  return parser.parse_args()


def _write_offline_manifest(
    app_guid,
    app_version,
    installer_path,
    installer_args,
    dest_path,
):
  with open(installer_path, 'rb') as f:
    installer_sha256 = sha256(f.read()).hexdigest()
  with open(_MANIFEST_TEMPLATE, encoding='utf-8') as f:
    template = Template(f.read())
  values = {
      'APP_GUID': app_guid,
      'INSTALLER_VERSION': app_version,
      'INSTALLER_NAME': basename(installer_path),
      'INSTALLER_HASH_SHA256': installer_sha256,
      'INSTALLER_SIZE': getsize(installer_path),
      'INSTALLER_ARGS': installer_args,
  }
  # The values go into XML attributes, which are in double quotes.
  contents = template.substitute({
      name: escape(str(value), {'"': '&quot;'})
      for name, value in values.items()
  })
  with open(dest_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(contents)


def _create_payload(prebuilt_dir, extra_files, work_dir):
  # Appending keeps Omaha's order of files. This matters because the
  # meta-installer launches the first executable in the tarball.
  tar_path = join(work_dir, 'payload.tar')
  copyfile(join(prebuilt_dir, 'payload.tar'), tar_path)
  # The meta-installer's minimal tar reader cannot skip PAX headers.
  with TarFile(tar_path, 'a', format=tarfile.GNU_FORMAT) as tar:
    for path in extra_files:
      tar.add(path, basename(path))

  bcj2_path = tar_path + '.bcj'
  check_call([join(prebuilt_dir, 'bcj2.exe'), tar_path, bcj2_path])

  result = bcj2_path + '.lzma'
  check_call([join(prebuilt_dir, 'lzma.exe'), 'e', bcj2_path, result])
  return result


def _add_resources(exe, payload, manifest):
  with open(payload, 'rb') as f:
    payload_data = f.read()
  with open(manifest, 'rb') as f:
    manifest_data = f.read()

  kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
  kernel32.BeginUpdateResourceW.argtypes = [ctypes.c_wchar_p, ctypes.c_bool]
  kernel32.BeginUpdateResourceW.restype = ctypes.c_void_p
  kernel32.UpdateResourceW.argtypes = [
      ctypes.c_void_p,
      ctypes.c_void_p,
      ctypes.c_void_p,
      ctypes.c_ushort,
      ctypes.c_char_p,
      ctypes.c_ulong,
  ]
  kernel32.UpdateResourceW.restype = ctypes.c_bool
  kernel32.EndUpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.c_bool]
  kernel32.EndUpdateResourceW.restype = ctypes.c_bool

  handle = kernel32.BeginUpdateResourceW(exe, False)
  if not handle:
    raise ctypes.WinError(ctypes.get_last_error())
  resources = [
      (_PAYLOAD_RESOURCE_TYPE, _PAYLOAD_RESOURCE_ID, payload_data),
      (_RT_MANIFEST, 1, manifest_data),
  ]
  for resource_type, resource_id, data in resources:
    if not kernel32.UpdateResourceW(
        handle, resource_type, resource_id, _LANG_NEUTRAL, data, len(data)
    ):
      error = ctypes.get_last_error()
      kernel32.EndUpdateResourceW(handle, True)
      raise ctypes.WinError(error)
  if not kernel32.EndUpdateResourceW(handle, False):
    raise ctypes.WinError(ctypes.get_last_error())


if __name__ == '__main__':
  sys.exit(main())
