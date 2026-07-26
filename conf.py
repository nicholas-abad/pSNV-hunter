import os

# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = 'pSNV-Hunter'
copyright = '2025, Nicholas Allen Baclig Abad'
author = 'Nicholas Allen Baclig Abad'
release = 'Beta 0.1'

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = ['myst_parser']

templates_path = ['_templates']

# The source directory is the repository root, so Sphinx will treat *any*
# markdown/rst under it as a document. Without the exclusions below it picks up
# ~49 licence and README files vendored inside .venv, which both floods the build
# with "document isn't included in any toctree" warnings and publishes pages for
# third-party dependencies.
exclude_patterns = [
    '_build',
    'Thumbs.db',
    '.DS_Store',
    '.venv',
    '.git',
    '.github',
    '.pytest_cache',
    'src/deprecated',
    'src/assets',  # holds a vendored dash-bootstrap README
    'tests',
    'example_data',
]



# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = 'sphinx_rtd_theme'
# '_static' was listed but does not exist, which warned on every build.
html_static_path = ['assets']
