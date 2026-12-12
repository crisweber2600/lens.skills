Feature: Authorize only one approved journey for development
  Background:
    Given I paused a BMad brainstorm about exporting a draft

  Scenario: The ordinary plan command requires a journey
    When I finish a new interview with both examples
    Then a general handoff is refused before any development brief exists

  Scenario: An approach cannot be approved for a different revision
    When I finish a new interview with both examples
    And I present an approach then change the proposed trial
    Then approving the earlier approach leaves the trial unapproved

  Scenario: The business rules still need to match the agreed examples
    When I finish a new interview with both examples
    And I approve an approach and write a contradictory boundary scenario
    Then Lens refuses to present the inconsistent journey
