"""E-GEO hosted app (open core).

The paid hosted service and its self-hostable source. It imports ``egeo`` for
collectors, the URL audit, ``fix-gaps`` and the fidelity gate. It is not part of
the PyPI package (``[tool.setuptools] packages = ["egeo"]``) and is deployed from
the repository with ``deploy/cloud/``. See ``cloud/README.md`` and
``openspec/changes/add-hosted-app/``.
"""
