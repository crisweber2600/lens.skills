Feature: The Lens archive installs independently of the host project
  Background:
    Given a copy of the Lens package sources with private notes and an unlisted file

  Scenario: Install the archive in a project that requires an incompatible PyYAML
    When I build the Lens archive
    Then the archive contains exactly the Lens Flow inventory and both companion skills
    And the extracted setup installation passes its runtime bundle check
    And the extracted skill lists the local Grill with Docs methods without changing the host environment

  Scenario: Source modification dates do not affect the archive
    Given a successful Lens archive build
    When I change source modification dates, including one before 1980
    And I build the Lens archive
    Then the archive is byte-for-byte identical to the previous build
    And the archive contains exactly the Lens Flow inventory and both companion skills
    And the extracted setup installation passes its runtime bundle check

  Scenario: An interrupted write preserves the previous archive until retry
    Given a successful Lens archive build
    When I change one packaged file and interrupt the archive write
    Then the injected write error leaves the previous archive intact and clears staging
    When I build the Lens archive
    Then the archive contains exactly the Lens Flow inventory and both companion skills
    And the retry publishes a different archive and clears staging
    And the extracted setup installation passes its runtime bundle check

  Scenario: Rebuilding a directly written ZIP retains its access settings
    Given a Lens archive written directly into dist with local access settings
    When I change one packaged file
    And I build the Lens archive
    Then the archive contains exactly the Lens Flow inventory and both companion skills
    And the rebuilt archive has changed and retains the previous access settings
    And the extracted setup installation passes its runtime bundle check

  Scenario: The previous ZIP survives a permissions error
    Given a successful Lens archive build
    When I change one packaged file
    And the rebuild cannot preserve the archive permissions
    Then the builder explains how to retry and keeps the previous archive intact

  Scenario: A missing inventory entry prevents distribution
    When I remove only the grilling entry from the bundled file list
    And I build the Lens archive
    Then packaging fails and names the omitted file

  Scenario: Inventory entries cannot traverse out of the skill
    When I append ../setup-lens/SKILL.md to the bundled file list
    And I build the Lens archive
    Then packaging fails and names the invalid entry

  Scenario: A missing Setup Lens helper inventory entry prevents distribution
    When I omit the setup helper from the bundled file list
    And I build the Lens archive
    Then packaging fails and names the omitted file

  Scenario Outline: Setup Lens requires a complete installation
    Given I build and extract the Lens archive
    When I remove <file> from the extracted skills
    Then the extracted setup installation fails its runtime bundle check and names the missing file

    Examples:
      | file                                   |
      | setup-lens/SKILL.md                    |
      | setup-lens/agents/openai.yaml          |
      | lens-flow/scripts/setup_lens.py        |
      | lens-flow/scripts/lens_hooks.py        |
      | lens-flow/scripts/inventory.py         |
      | lens-flow/scripts/registration.py      |
      | lens-refresh/SKILL.md                  |
      | lens-refresh/agents/openai.yaml        |
      | lens-flow/scripts/remotes.py           |
      | lens-flow/scripts/proof.py             |
      | lens-flow/scripts/wiki.py              |
      | lens-flow/scripts/refresh.py           |
