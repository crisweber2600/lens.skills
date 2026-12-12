Feature: Keep Lens guidance active in the Home Repo

  Background:
    Given the Lens ZIP is installed in an isolated Home Repo

  Scenario: Enable Lens on approval even without repositories and repair on resume
    When I propose an empty Home Repo
    Then no Lens guidance or Codex hooks have been installed
    When I approve the current setup proposal
    Then both Codex events direct the agent to the installed Lens skill
    When I remove the prompt hook
    Then setup verification reports incomplete hooks without repairing them
    When I resume setup twice
    Then both Codex events direct the agent to the installed Lens skill

  Scenario: Add Lens to an existing Home Repo without replacing project settings
    Given the Home Repo already has guidance, a session hook and Codex preferences
    When I install the Lens hooks twice without a setup draft
    Then both Codex events direct the agent to the installed Lens skill
    And the original guidance, hook and preferences are preserved

  Scenario: A malformed hooks file leaves the approved registration intact
    Given the Home Repo has malformed Codex hooks and a proposed checkout
    When I approve the current setup proposal
    Then the verified map has exactly the approved repository and product links
    And setup reports incomplete hooks and preserves the malformed file

  Scenario: Stop checks Lens delivery claims from a nested working directory
    Given a Lens journey has a delivery brief
    When I install the Lens hooks twice without a setup draft
    Then the Stop hook challenges completion claims without current proof
    And the Stop hook allows genuine design questions and open status
