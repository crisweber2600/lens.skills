Feature: Set up local repositories in a Home Repo

  Background:
    Given a clean Lens installation and isolated local Git checkouts

  @success
  Scenario: Save the reviewed proposal and check the reopened map
    When I scan the supplied parent for repositories
    Then the proposal groups the nested checkouts and excludes the experiment
    When I approve the current setup proposal
    Then the verified map has exactly the approved repository and product links
    And the source checkouts are unchanged

  @boundary
  Scenario Outline: Approval belongs to one Home Repo, user and topic
    Given a pending local proposal and a <context> proposal with <selection> selections
    When I submit the local proposal's approval in the other context
    Then both setup proposals and maps are unchanged
    When I approve the current setup proposal
    Then the verified map has exactly the approved repository and product links
    And the shared map contains no private setup data
    And the source checkouts are unchanged

    Examples:
      | context         | selection |
      | different Home  | different |
      | different Home  | identical |
      | different user  | identical |
      | different topic | identical |

  @shared-checkout
  Scenario: Register one shared checkout for two products
    When I scan the supplied parent for repositories
    And I select only the shared checkout for both products
    And I approve the current setup proposal
    Then the verified map has exactly the approved repository and product links
    And the source checkouts are unchanged

  @empty-home
  Scenario: Approve an empty selection in a clean Home Repo
    When I scan the supplied parent for repositories
    And I select no repositories
    And I approve the current setup proposal
    Then the verified map has exactly the approved repository and product links
    And setup confirms the empty selection without asking for a repository
    And the source checkouts are unchanged

  @selection
  Scenario: Revise and clarify a proposal before approving it
    When I scan the supplied parent for repositories
    Then the proposal groups the nested checkouts and excludes the experiment
    When I select the Orchard web checkout and the shared checkout
    Then the edited proposal is pending and the map is unchanged
    When I ask for clarification of the edited proposal
    Then the edited proposal is pending and the map is unchanged
    When I approve the earlier setup revision
    Then the current edited proposal and map are unchanged
    When I approve the current setup proposal
    Then the verified map has exactly the approved repository and product links
    And the source checkouts are unchanged

  @stale-selection
  Scenario: Reject an unknown path and an earlier revision of an edited proposal
    Given an edited setup proposal and its earlier revision
    When I submit an edit containing an unknown repository
    Then the current edited proposal and map are unchanged
    When I approve the earlier setup revision
    Then the current edited proposal and map are unchanged
    And the source checkouts are unchanged

  @stale-selection
  Scenario Outline: Reject the current approval after its inputs change
    Given an edited setup proposal and its earlier revision
    When <change> changes the inputs to that approval
    And I attempt to approve the current setup revision
    Then the current edited proposal and map are unchanged
    And the source checkouts are unchanged

    Examples:
      | change               |
      | a replaced checkout  |
      | a newer map revision |

  @pr-review
  Scenario: Approving a working trunk does not activate a PR reviewer
    When I select the develop trunk on a checkout whose default is main
    And I approve the current setup proposal
    Then the reopened PR options offer GitHub and Azure DevOps on develop
    And PR review still requires its own approval
    And the source checkouts are unchanged
