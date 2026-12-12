Feature: Carry an idea through planning into verified development
  Background:
    Given I paused a BMad brainstorm about exporting a draft

  Scenario: Resume the conversation before choosing a scope
    When I resume in another process
    Then the original goal and attributed ideas are still in order
    When I choose grill-with-docs
    Then the completed brainstorm leads to the focused questions

  Scenario: Only available Wayfinder decisions can be picked up
    Given I choose wayfinder
    And the file name depends on the export format
    Then only the format question is ready
    And handoff is blocked by "d1"
    When I settle the format
    Then only the file name question is ready
    When I settle the file name, add a question depending on it and reopen the format
    Then only the format question is ready

  Scenario Outline: Incomplete planning cannot start development
    Given I choose <route>
    And I complete the plan except for <gap>
    Then handoff is blocked by "<reason>"

    Examples:
      | route           | gap                  | reason       |
      | wayfinder       | an in-scope unknown  | unknown      |
      | wayfinder       | an answered cycle    | cycle        |
      | grill-with-docs | a null answer        | d1           |
      | grill-with-docs | the boundary proof   | boundary     |
      | grill-with-docs | independent review   | review       |

  Scenario Outline: Development receives the decisions and proof obligations
    Given I choose <route>
    When I hand off the reviewed plan
    Then the PStack brief preserves the goal, scope, decisions and examples

    Examples:
      | route           |
      | grill-with-docs |
      | wayfinder       |

  Scenario: A proposed exception waits for the user and stays in the reviewed scope
    Given I choose grill-with-docs
    And Lens suggests skipping a hosted preview for this offline export
    Then handoff is blocked by "preview"
    When I accept the exception and hand off the reviewed plan
    Then PStack receives the scoped exception and replacement check
    And reopening that choice invalidates the handoff

  Scenario: The latest result must belong to the current brief
    Given I choose grill-with-docs
    And I hand off the reviewed plan
    When I check export before creating the draft
    Then the failed command and its error are recorded
    When I create the draft and repeat the check
    Then the exported data matches the draft and the boundary is still unchecked
    When I change the agreed file name
    Then the old brief cannot run another check
    And handoff requires a new review and cannot reuse the old check

  Scenario: Successful commands can still leave the outcome unproven
    Given I choose grill-with-docs
    And I hand off the reviewed plan
    When I check a script that prints success without creating an export
    Then status reports a zero exit without claiming verification
    When I change the script
    Then its saved result is stale

  Scenario: A boundary check tests the error and its side effects
    Given I choose grill-with-docs
    And I hand off the reviewed plan
    When I check that an absent draft is rejected without exporting anything
    Then the boundary receipt shows the rejection and absence of output
