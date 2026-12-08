"""Shared defaults used across models, config registry, and routes."""

# Common video/container extensions accepted by default (names may be arbitrary).
DEFAULT_EXTENSIONS = (
    '.mkv,.mp4,.m4v,.mov,.avi,.wmv,.flv,.webm,'
    '.ts,.m2ts,.mts,.m2t,.tp,.trp,.mpg,.mpeg,.mpe,.m1v,.m2v,'
    '.vob,.ogv,.ogm,.rm,.rmvb,.3gp,.asf,.f4v,.divx,.dv,.wtv,.mxf'
)
DEFAULT_EXCLUDE_DIRS = 'sample,subs'

# Shipped default before common video formats were expanded.
LEGACY_DEFAULT_EXTENSIONS = '.mkv,.mp4,.avi,.mov,.wmv,.flv'
