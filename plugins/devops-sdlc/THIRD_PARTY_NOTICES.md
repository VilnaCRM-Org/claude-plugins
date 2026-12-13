# Third-party notices

This plugin adapts ideas, and in one place a short block of text, from the public skill repositories listed here.
Each entry gives the source, the commit that was read, the licence and the copyright notice, followed by the licence texts.

The notices test (`tests/test_companion_check.py`) matches every adapted header comment and every adapted source record under `skills/` with an entry of this file, and every entry with an adapted block.

Rules that the test enforces:

- Only a source under MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause or ISC may be copied. A source under MPL-2.0 or CC-BY-4.0 needs a written `Reason:` line and is then used as a link only, never as copied text.
- Every adapted header comment names the source URL, the commit, the licence and the change made, and agrees with the entry of its source.
- Each entry names a commit of 40 hex characters, or says `not recorded` and why, and carries a copyright notice that is not a placeholder.

## X-07 pulumi/agent-skills

- Source: <https://github.com/pulumi/agent-skills>
- Commit: 973a156dcf5b67e4647ddbeeb52656ab6ab73652
- Licence: Apache-2.0
- Copyright notice: No copyright holder is named. The LICENSE file at the commit above is the unmodified Apache-2.0 text with its placeholder line `Copyright [yyyy] [name of copyright owner]`, and the repository has no NOTICE file; the source is published by the pulumi organisation.
- Used in: `skills/contabo-hosting` and `skills/cloudflare-edge`
- Change: the best-practices and component ideas are rewritten to the offline `pulumi_validate` make target and to reading the CI preview artifact; no text is copied and no deploy step remains.

## X-09 cloudflare/skills

- Source: <https://github.com/cloudflare/skills>
- Commit: a1a43d22585ad23bc4e51dc45dd70be030315939
- Licence: Apache-2.0
- Copyright notice: No copyright holder is named. The LICENSE file at the commit above is the unmodified Apache-2.0 text with its placeholder line `Copyright [yyyy] [name of copyright owner]`, and the repository has no NOTICE file; the source is published by the cloudflare organisation.
- Used in: `skills/cloudflare-edge` (the `cloudflare-one` skill, Access and Tunnel rules)
- Change: rewritten to Pulumi validation and the CI preview artifact; dashboard and API write steps removed.

## X-12 grafana/skills

- Source: <https://github.com/grafana/skills>
- Commit: 8fb72a527961f05e708f53d2a0500709e12d7970
- Licence: Apache-2.0
- Copyright notice: Copyright 2026 Grafana Labs, as written in the LICENSE file at the commit above.
- Used in: `skills/alert-path` (the k6 and k6 trend analysis skills)
- Change: the scenario, threshold and trend ideas are rewritten to k6 Job manifests, the alert-bridge contract and allowlisted make targets; no text is copied.

## X-13 VictoriaMetrics/skills

- Source: <https://github.com/VictoriaMetrics/skills>
- Commit: b179e2e86f3c701823050b9b82ca006cafc0afa7
- Licence: Apache-2.0
- Copyright notice: No copyright holder is named. The LICENSE file at the commit above is the unmodified Apache-2.0 text with its placeholder line `Copyright [yyyy] [name of copyright owner]`, and the repository has no NOTICE file; the source is published by the VictoriaMetrics organisation.
- Used in: `skills/observability-stack` (the query, rules and cardinality skills)
- Change: the query ideas are rewritten to chart values, rule files and `observe.py` queries; raw `curl` is replaced by the allowlisted helper; no text is copied.

## X-17 LukasNiessen/kubernetes-skill

- Source: <https://github.com/LukasNiessen/kubernetes-skill>
- Commit: 34f93c1e409156958cc7c410ab1aa88ab512f10f
- Licence: MIT
- Copyright notice: Copyright 2025 Lukas Niessen, as written in the LICENSE file at the commit above.
- Used in: `skills/helm-chart-conventions` (the failure-mode checklist)
- Change: the checklist is own text tied to the G1, G2 and G8 rules of this plugin; no text is copied.

## X-18 nitinjain999/platform-skills

- Source: <https://github.com/nitinjain999/platform-skills>
- Commit: 3a8e52688150d4a6988345abe5491675b5f4f4b2
- Licence: Apache-2.0, with a NOTICE file whose attribution text is copied below
- Copyright notice: Copyright 2026 Nitin Jain, as written in the NOTICE file at the commit above.
- NOTICE text (attribution notices of the NOTICE file at the commit above, which also records code from fluxcd/agent-skills that this plugin does not use):
  - Platform Skills, Copyright 2026 Nitin Jain. This project is licensed under the Apache License, Version 2.0.
  - `examples/fluxcd/repo-audit/scripts` contains code from fluxcd/agent-skills, Copyright 2026 The Flux authors, Apache-2.0, upstream v0.2.0.
- Used in: `skills/helm-chart-conventions`, `skills/supply-chain`, `skills/progressive-delivery`, `skills/gitops-promotion` and `skills/cluster-operations` (read only, no text is copied)
- Change: the helm chart, supply-chain, rollout and promotion ideas are rewritten to the `vilna-service` library chart, cosign, SBOM and provenance checks, Argo Rollouts analysis templates and the GitOps write path; no text is copied.

## X-21 laurigates/claude-plugins

- Source: <https://github.com/laurigates/claude-plugins>
- Commit: 9785703996cf8fb9f78f80c7d78c0ac51fa1e75e
- Licence: MIT
- Copyright notice: Copyright (c) 2026 Lauri Gates, as written in the LICENSE file at the commit above.
- Used in: `skills/feature-flags` (the OpenFeature and GO Feature Flag skills)
- Change: the ideas are rewritten to the relay values of this platform and the flag-file checks; no text is copied.

## Licence text: Apache-2.0

```text

                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION

   1. Definitions.

      "License" shall mean the terms and conditions for use, reproduction,
      and distribution as defined by Sections 1 through 9 of this document.

      "Licensor" shall mean the copyright owner or entity authorized by
      the copyright owner that is granting the License.

      "Legal Entity" shall mean the union of the acting entity and all
      other entities that control, are controlled by, or are under common
      control with that entity. For the purposes of this definition,
      "control" means (i) the power, direct or indirect, to cause the
      direction or management of such entity, whether by contract or
      otherwise, or (ii) ownership of fifty percent (50%) or more of the
      outstanding shares, or (iii) beneficial ownership of such entity.

      "You" (or "Your") shall mean an individual or Legal Entity
      exercising permissions granted by this License.

      "Source" form shall mean the preferred form for making modifications,
      including but not limited to software source code, documentation
      source, and configuration files.

      "Object" form shall mean any form resulting from mechanical
      transformation or translation of a Source form, including but
      not limited to compiled object code, generated documentation,
      and conversions to other media types.

      "Work" shall mean the work of authorship, whether in Source or
      Object form, made available under the License, as indicated by a
      copyright notice that is included in or attached to the work
      (an example is provided in the Appendix below).

      "Derivative Works" shall mean any work, whether in Source or Object
      form, that is based on (or derived from) the Work and for which the
      editorial revisions, annotations, elaborations, or other modifications
      represent, as a whole, an original work of authorship. For the purposes
      of this License, Derivative Works shall not include works that remain
      separable from, or merely link (or bind by name) to the interfaces of,
      the Work and Derivative Works thereof.

      "Contribution" shall mean any work of authorship, including
      the original version of the Work and any modifications or additions
      to that Work or Derivative Works thereof, that is intentionally
      submitted to Licensor for inclusion in the Work by the copyright owner
      or by an individual or Legal Entity authorized to submit on behalf of
      the copyright owner. For the purposes of this definition, "submitted"
      means any form of electronic, verbal, or written communication sent
      to the Licensor or its representatives, including but not limited to
      communication on electronic mailing lists, source code control systems,
      and issue tracking systems that are managed by, or on behalf of, the
      Licensor for the purpose of discussing and improving the Work, but
      excluding communication that is conspicuously marked or otherwise
      designated in writing by the copyright owner as "Not a Contribution."

      "Contributor" shall mean Licensor and any individual or Legal Entity
      on behalf of whom a Contribution has been received by Licensor and
      subsequently incorporated within the Work.

   2. Grant of Copyright License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      copyright license to reproduce, prepare Derivative Works of,
      publicly display, publicly perform, sublicense, and distribute the
      Work and such Derivative Works in Source or Object form.

   3. Grant of Patent License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      (except as stated in this section) patent license to make, have made,
      use, offer to sell, sell, import, and otherwise transfer the Work,
      where such license applies only to those patent claims licensable
      by such Contributor that are necessarily infringed by their
      Contribution(s) alone or by combination of their Contribution(s)
      with the Work to which such Contribution(s) was submitted. If You
      institute patent litigation against any entity (including a
      cross-claim or counterclaim in a lawsuit) alleging that the Work
      or a Contribution incorporated within the Work constitutes direct
      or contributory patent infringement, then any patent licenses
      granted to You under this License for that Work shall terminate
      as of the date such litigation is filed.

   4. Redistribution. You may reproduce and distribute copies of the
      Work or Derivative Works thereof in any medium, with or without
      modifications, and in Source or Object form, provided that You
      meet the following conditions:

      (a) You must give any other recipients of the Work or
          Derivative Works a copy of this License; and

      (b) You must cause any modified files to carry prominent notices
          stating that You changed the files; and

      (c) You must retain, in the Source form of any Derivative Works
          that You distribute, all copyright, patent, trademark, and
          attribution notices from the Source form of the Work,
          excluding those notices that do not pertain to any part of
          the Derivative Works; and

      (d) If the Work includes a "NOTICE" text file as part of its
          distribution, then any Derivative Works that You distribute must
          include a readable copy of the attribution notices contained
          within such NOTICE file, excluding those notices that do not
          pertain to any part of the Derivative Works, in at least one
          of the following places: within a NOTICE text file distributed
          as part of the Derivative Works; within the Source form or
          documentation, if provided along with the Derivative Works; or,
          within a display generated by the Derivative Works, if and
          wherever such third-party notices normally appear. The contents
          of the NOTICE file are for informational purposes only and
          do not modify the License. You may add Your own attribution
          notices within Derivative Works that You distribute, alongside
          or as an addendum to the NOTICE text from the Work, provided
          that such additional attribution notices cannot be construed
          as modifying the License.

      You may add Your own copyright statement to Your modifications and
      may provide additional or different license terms and conditions
      for use, reproduction, or distribution of Your modifications, or
      for any such Derivative Works as a whole, provided Your use,
      reproduction, and distribution of the Work otherwise complies with
      the conditions stated in this License.

   5. Submission of Contributions. Unless You explicitly state otherwise,
      any Contribution intentionally submitted for inclusion in the Work
      by You to the Licensor shall be under the terms and conditions of
      this License, without any additional terms or conditions.
      Notwithstanding the above, nothing herein shall supersede or modify
      the terms of any separate license agreement you may have executed
      with Licensor regarding such Contributions.

   6. Trademarks. This License does not grant permission to use the trade
      names, trademarks, service marks, or product names of the Licensor,
      except as required for reasonable and customary use in describing the
      origin of the Work and reproducing the content of the NOTICE file.

   7. Disclaimer of Warranty. Unless required by applicable law or
      agreed to in writing, Licensor provides the Work (and each
      Contributor provides its Contributions) on an "AS IS" BASIS,
      WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or
      implied, including, without limitation, any warranties or conditions
      of TITLE, NON-INFRINGEMENT, MERCHANTABILITY, or FITNESS FOR A
      PARTICULAR PURPOSE. You are solely responsible for determining the
      appropriateness of using or redistributing the Work and assume any
      risks associated with Your exercise of permissions under this License.

   8. Limitation of Liability. In no event and under no legal theory,
      whether in tort (including negligence), contract, or otherwise,
      unless required by applicable law (such as deliberate and grossly
      negligent acts) or agreed to in writing, shall any Contributor be
      liable to You for damages, including any direct, indirect, special,
      incidental, or consequential damages of any character arising as a
      result of this License or out of the use or inability to use the
      Work (including but not limited to damages for loss of goodwill,
      work stoppage, computer failure or malfunction, or any and all
      other commercial damages or losses), even if such Contributor
      has been advised of the possibility of such damages.

   9. Accepting Warranty or Additional Liability. While redistributing
      the Work or Derivative Works thereof, You may choose to offer,
      and charge a fee for, acceptance of support, warranty, indemnity,
      or other liability obligations and/or rights consistent with this
      License. However, in accepting such obligations, You may act only
      on Your own behalf and on Your sole responsibility, not on behalf
      of any other Contributor, and only if You agree to indemnify,
      defend, and hold each Contributor harmless for any liability
      incurred by, or claims asserted against, such Contributor by reason
      of your accepting any such warranty or additional liability.
```

## Licence text: MIT

```text
MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
