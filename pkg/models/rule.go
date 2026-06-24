package models

import "strings"

// DelegationRule represents a rule to automatically assign projects to delegates
type DelegationRule struct {
	ID               string
	Name             string
	Conditions       map[string]string // e.g., {"tag": "backend"}
	TargetDelegateID string            // optional, for specific assignment
	Priority         int
}

// NewDelegationRule creates a new DelegationRule instance
func NewDelegationRule(id, name string, conditions map[string]string, targetDelegateID string, priority int) *DelegationRule {
	if conditions == nil {
		conditions = make(map[string]string)
	}
	return &DelegationRule{
		ID:               id,
		Name:             name,
		Conditions:       conditions,
		TargetDelegateID: targetDelegateID,
		Priority:         priority,
	}
}

// IsValid checks if the rule has the required fields and makes logical sense
func (r *DelegationRule) IsValid() bool {
	if strings.TrimSpace(r.ID) == "" {
		return false
	}
	if strings.TrimSpace(r.Name) == "" {
		return false
	}
	// A rule should have at least one condition to be useful
	if len(r.Conditions) == 0 {
		return false
	}
	return true
}
