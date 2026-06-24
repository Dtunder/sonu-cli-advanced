package models

import "testing"

func TestNewDelegationRule(t *testing.T) {
	conditions := map[string]string{"tag": "backend"}
	r := NewDelegationRule("rule-1", "Backend Rule", conditions, "del-1", 10)

	if r.ID != "rule-1" {
		t.Errorf("Expected ID 'rule-1', got '%s'", r.ID)
	}
	if r.Name != "Backend Rule" {
		t.Errorf("Expected Name 'Backend Rule', got '%s'", r.Name)
	}
	if r.TargetDelegateID != "del-1" {
		t.Errorf("Expected TargetDelegateID 'del-1', got '%s'", r.TargetDelegateID)
	}
	if r.Priority != 10 {
		t.Errorf("Expected Priority 10, got %d", r.Priority)
	}
	if r.Conditions["tag"] != "backend" {
		t.Errorf("Expected condition tag='backend', got '%s'", r.Conditions["tag"])
	}
}

func TestNewDelegationRuleNilConditions(t *testing.T) {
	r := NewDelegationRule("rule-2", "Nil Cond", nil, "", 0)
	if r.Conditions == nil {
		t.Error("Expected Conditions to be initialized, got nil")
	}
}

func TestDelegationRuleIsValid(t *testing.T) {
	tests := []struct {
		name string
		rule *DelegationRule
		want bool
	}{
		{
			name: "Valid Rule",
			rule: NewDelegationRule("rule-1", "Valid", map[string]string{"key": "val"}, "", 1),
			want: true,
		},
		{
			name: "Empty ID",
			rule: NewDelegationRule("", "Valid", map[string]string{"key": "val"}, "", 1),
			want: false,
		},
		{
			name: "Empty Name",
			rule: NewDelegationRule("rule-2", "", map[string]string{"key": "val"}, "", 1),
			want: false,
		},
		{
			name: "Empty Conditions",
			rule: NewDelegationRule("rule-3", "Valid", nil, "", 1),
			want: false,
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := tt.rule.IsValid(); got != tt.want {
				t.Errorf("DelegationRule.IsValid() = %v, want %v", got, tt.want)
			}
		})
	}
}
