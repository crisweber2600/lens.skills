Feature: Build the Home Repo wiki during setup

  Background:
    Given a clean Lens installation and isolated local Git checkouts

  Scenario: Document the first repository and keep its review when more repositories are added
    When I approve an empty Home Repo from the installed setup command
    Then setup verifies the wiki landing page with no reviews pending
    When I register a documented checkout for product "Dispatch"
    Then setup writes the repository and product pages with reviews pending
    When I submit a review for an earlier main revision
    And I submit a current review citing a file only in the working tree
    Then the wiki pages and review queue are unchanged
    When I submit the current technical and product reviews with tracked citations
    Then the verified wiki contains the reviewed technical and product documentation
    When I add a second documented checkout for product "Receiving"
    Then setup queues only the added checkout and its product for review
    And the reviewed documentation remains in its original pages

  Scenario: Use project-local Aspireify for an existing polyglot app and reuse its approved host
    When I register a Node caller and Python API with Aspire installation deferred
    Then setup lists both workloads and public extension queries without installing agent skills
    When I make the Aspireify skill available in the Home Repo
    Then setup routes the existing application to the local Aspireify skill
    When I propose one Home Repo AppHost with the caller referencing the API
    Then no AppHost or service reference is published before approval
    When I approve the exact AppHost proposal
    Then the saved AppHost and product wiki agree on the caller and dependency
    And the service paths resolve privately without changing the source checkout
