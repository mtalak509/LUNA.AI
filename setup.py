"""Isolate setuptools staging so deleted modules cannot leak into later wheels."""

from tempfile import TemporaryDirectory

from setuptools import setup

with TemporaryDirectory(prefix="luna-build-") as staging:
    setup(options={"build": {"build_base": staging}})
