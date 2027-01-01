# A small stand-in for the task container: the same Python, the PDF and
# office text tools, and the document libraries that most dev task images
# install (python-docx, openpyxl, PyMuPDF). Local tests only.
FROM python:3.13-slim-trixie
RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils catdoc unzip zip file \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir python-docx==1.2.0 openpyxl==3.1.5 PyMuPDF==1.28.2
