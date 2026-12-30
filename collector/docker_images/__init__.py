"""Docker Images page data collection.

Public entry points: :func:`collect_docker_images` (service) and
:func:`load_config`; the CLI target is ``collect docker-images``.
"""

from __future__ import annotations

from .config import DockerImagesConfig, load_config
from .service import collect_docker_images

__all__ = ["DockerImagesConfig", "collect_docker_images", "load_config"]
