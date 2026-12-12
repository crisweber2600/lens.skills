Feature: Carry an approved project workflow into PStack delivery

  Scenario Outline: Prepare reviewed stories and dependency tickets for <tracker>
    Given a clean Lens installation and isolated local Git checkouts
    When I scan the supplied parent for repositories
    And I select the Orchard web checkout and the shared checkout
    And I approve the current setup proposal
    Then the verified map has exactly the approved repository and product links
    When I propose a <tracker> tracker at <destination> and PStack preferences for Orchard
    And I approve and reopen the proposed project workflow
    And I record Orchard's agreed journey through architecture approval
    And I prepare stories and prerequisite tickets for that journey
    Then the packet uses Orchard's approved workflow and preserves both stories
    And PStack handoff requires development approval
    When I review the ticket packet and approve development
    Then the PStack brief carries the workflow settings and the ticket board respects prerequisites
    And the tracker preview uses the approved destination, stories and prerequisites
    And PStack dispatch selects only the ready ticket
    When I record <reference> as a reference for the first ticket
    Then the board and PStack brief show the expected <tracker> reference
    And the source checkouts are unchanged

    Examples:
      | tracker | destination            | reference                                      |
      | local   | docs/backlog           | ORCH-12                                        |
      | github  | orchard/web            | https://github.com/orchard/web/issues/12       |
      | gitlab  | orchard/ui/web         | https://gitlab.com/orchard/ui/web/-/issues/12   |
      | linear  | orchard/ORCH           | ORCH-12                                        |
      | custom  | Orchard Planning Queue | Orchard Planning Queue#WEB-12                  |
