package config

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/Dtunder/sonu-cli-advanced/pkg/models"
)

func TestLoadAndSaveDelegationRules(t *testing.T) {
	// Setup a temporary directory for testing
	tempDir, err := os.MkdirTemp("", "config_test")
	if err != nil {
		t.Fatalf("Failed to create temp dir: %v", err)
	}
	defer os.RemoveAll(tempDir)

	tempFile := filepath.Join(tempDir, "test_rules.yaml")

	// Create a sample config
	expectedConfig := &DelegationConfig{
		Rules: []models.DelegationRule{
			{
				ID:          "test-rule-1",
				Description: "Test Rule 1",
				Conditions:  []string{"cond1", "cond2"},
				Action:      "action1",
			},
			{
				ID:          "test-rule-2",
				Description: "Test Rule 2",
				Conditions:  []string{"cond3"},
				Action:      "action2",
			},
		},
	}

	// Test SaveDelegationRules
	err = SaveDelegationRules(tempFile, expectedConfig)
	if err != nil {
		t.Fatalf("SaveDelegationRules failed: %v", err)
	}

	// Verify file exists
	if _, err := os.Stat(tempFile); os.IsNotExist(err) {
		t.Fatalf("Saved file does not exist: %s", tempFile)
	}

	// Test LoadDelegationRules
	loadedConfig, err := LoadDelegationRules(tempFile)
	if err != nil {
		t.Fatalf("LoadDelegationRules failed: %v", err)
	}

	// Verify loaded content matches expected content
	if len(loadedConfig.Rules) != len(expectedConfig.Rules) {
		t.Fatalf("Expected %d rules, got %d", len(expectedConfig.Rules), len(loadedConfig.Rules))
	}

	for i, expectedRule := range expectedConfig.Rules {
		loadedRule := loadedConfig.Rules[i]
		if loadedRule.ID != expectedRule.ID {
			t.Errorf("Rule %d ID mismatch. Expected %s, got %s", i, expectedRule.ID, loadedRule.ID)
		}
		if loadedRule.Description != expectedRule.Description {
			t.Errorf("Rule %d Description mismatch. Expected %s, got %s", i, expectedRule.Description, loadedRule.Description)
		}
		if len(loadedRule.Conditions) != len(expectedRule.Conditions) {
			t.Errorf("Rule %d Conditions length mismatch. Expected %d, got %d", i, len(expectedRule.Conditions), len(loadedRule.Conditions))
		}
		for j, expectedCond := range expectedRule.Conditions {
			if loadedRule.Conditions[j] != expectedCond {
				t.Errorf("Rule %d Condition %d mismatch. Expected %s, got %s", i, j, expectedCond, loadedRule.Conditions[j])
			}
		}
		if loadedRule.Action != expectedRule.Action {
			t.Errorf("Rule %d Action mismatch. Expected %s, got %s", i, expectedRule.Action, loadedRule.Action)
		}
	}
}
