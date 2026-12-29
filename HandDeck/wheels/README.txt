The ready-to-use download (https://shogy-hr.com/handdeck/) has the Python packages HandDeck needs here, as
Windows wheels from PyPI (unmodified):

openvr-2.18.401-py3-none-any.whl
grpcio-1.86.1-cp312-cp312-win_amd64.whl
protobuf-7.37.1-cp310-abi3-win_amd64.whl
pillow-13.0.0-cp312-cp312-win_amd64.whl
numpy-2.5.5-cp312-cp312-win_amd64.whl
typing_extensions-4.16.0-py3-none-any.whl
pystray-0.19.5-py2.py3-none-any.whl
six-1.17.0-py2.py3-none-any.whl
qrcodegen-1.8.0-py3-none-any.whl

Running from this source code: put those files in this folder (pip download <name>==<version>
--only-binary=:all: --platform win_amd64 --python-version 3.12 -d .), then start SC-HANDDECK.bat.
