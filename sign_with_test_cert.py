# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this file,
# You can obtain one at http://mozilla.org/MPL/2.0/.

"""Signs a binary with Omaha's test certificate and writes the result to a new
file. The binary is not signed in place because GN actions must not modify
their inputs.
"""

from argparse import ArgumentParser
from shutil import copyfile
from subprocess import check_call

import sys

_PASSWORD = 'test'


def main():
  parser = ArgumentParser(description=__doc__)
  parser.add_argument('certificate')
  parser.add_argument('source')
  parser.add_argument('target')
  args = parser.parse_args()
  copyfile(args.source, args.target)
  check_call([
      'signtool', 'sign', '/fd', 'SHA256', '/f', args.certificate,
      '/p', _PASSWORD, args.target
  ])
  return 0


if __name__ == '__main__':
  sys.exit(main())
