# Maintainer checklist

The source and builds are local until a maintainer authorizes distribution.

1. Confirm ownership, license, repository visibility and the distribution name. Check for conflicting imports named lawra. Keep a new repository independent of the web application. Publish only this tracked tree. Never include .env files, tokens or user messages.
2. Require passing CI and review the changelog. Run python -m build from a clean checkout. Inspect wheel and sdist contents, run python -m twine check dist/*, and test the installed wheel in a fresh environment.
3. Use a new pending test bot and disposable files. Test commands, callback, consent, Stop, uploads, download limits and webhook verification with the real operator. Revoke temporary keys. Record any limitations.
4. Configure a protected publishing environment using [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/). Set up TestPyPI and PyPI separately. The included CI workflow only tests and builds. No uploads run on push.
5. Follow the [packaging guide](https://packaging.python.org/en/latest/tutorials/packaging-projects/). Test a versioned prerelease on TestPyPI with dependencies installed separately. Verify the artifact in isolation. After owner approval, publish the exact reviewed artifacts to PyPI. Check installation and tag the matching commit. Never reuse a released version number.

## 0.1.0a1

Initial v1 alpha with async polling, direct chat replies, callbacks, scoped file transfers and signed webhook receiver. No production delivery guarantee or automatic hosting.
