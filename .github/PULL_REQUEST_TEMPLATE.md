## Description
<!-- Briefly describe what this PR does and why -->

## Type of Change
- [ ] Bug fix (non-breaking change which fixes an issue)
- [ ] New feature (non-breaking change which adds functionality)
- [ ] Breaking change (fix or feature that would cause existing functionality to not work as expected)
- [ ] Documentation update

## GEO Impact
<!-- If this changes GEO optimization behavior, please explain -->
- [ ] Changes optimization methodology
- [ ] Adds new GEO features
- [ ] Improves existing GEO features
- [ ] No GEO methodology changes

## Testing
<!-- Required. Run the FULL suite yourself and paste the result. See CONTRIBUTING.md > Test Evidence -->
- [ ] I ran `python -m pytest tests/ -q` on the commit below
- [ ] I added tests for the new behaviour
- [ ] Manual testing completed

Commit:
Summary line (e.g. `354 passed, 1 skipped`):

## Third-Party Provider
<!-- Only if this PR makes E-GEO call an external commercial service. Otherwise delete this section. -->
<!-- See CONTRIBUTING.md > Third-Party Provider Integrations. PRs that meet neither admission criterion are closed. -->
- Admission criterion claimed, (a) new capability or (b) user issue, and why:
- My affiliation with the provider:
- Maintainer handle added to `collectors/README.md`:
- [ ] Sanitized real request/response for every endpoint or mode used
- [ ] Output of one live collector pass
- [ ] Output of `openspec validate <change-id> --strict`
- [ ] No pricing, quotas, sign-up links or tracking parameters

## Checklist
- [ ] My code follows the style guidelines of this project
- [ ] I have performed a self-review of my own code
- [ ] I have commented my code, particularly in hard-to-understand areas
- [ ] I have made corresponding changes to the documentation
- [ ] My changes generate no new warnings
- [ ] I have added tests that prove my fix is effective or that my feature works
- [ ] New and existing unit tests pass locally with my changes
- [ ] Any dependent changes have been merged and published

## Research Citation
<!-- If applicable, cite relevant findings from the E-GEO paper (arXiv:2511.20867) -->
<!-- Example: Based on finding X from section Y of the paper -->

## Additional Notes
<!-- Any additional information for reviewers -->
