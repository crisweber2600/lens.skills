Feature: Recover an approved local setup without overwriting another user's edit

  Background:
    Given a clean Lens installation and isolated local Git checkouts

  @interrupted-save
  Scenario: Resume after process death with one approved link staged
    When I scan the supplied parent for repositories
    And I select only the shared checkout for both products
    And the process dies after staging the shared repository and its first link
    Then no unverified save has been confirmed or published
    When I resume the interrupted setup twice
    Then the verified map has exactly the approved repository and product links
    And the second resume leaves the published map byte-for-byte intact
    And the source checkouts are unchanged

  @concurrent-edit
  Scenario: Preserve a link removed after the approval completed
    When I scan the supplied parent for repositories
    And I select only the shared checkout for both products
    And I approve the current setup proposal
    Then the verified map has exactly the approved repository and product links
    When another user removes the Orchard link from the published map
    And I try to confirm or resume the original approval
    Then the newer revision and the removed link are preserved
    And independent setup work can still be saved in the Home Repo
    And the source checkouts are unchanged

  @concurrent-edit
  Scenario: Preserve a link removed between the recovery check and publish
    Given the shared checkout is already registered for Orchard
    When I scan the supplied parent for repositories
    And I select only the shared checkout for both products
    And the process dies after staging the shared repository and its first link
    Then no unverified save has been confirmed or published
    When another user removes the Orchard link after recovery finishes staging
    And I try to confirm or resume the original approval
    Then the newer revision and the removed link are preserved
    And independent setup work can still be saved in the Home Repo
    And the source checkouts are unchanged
