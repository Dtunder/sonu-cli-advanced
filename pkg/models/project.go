package models

import "strings"

// Project represents a delegatable project task
type Project struct {
	ID                 string
	Name               string
	Description        string
	Tags               []string
	Status             string
	AssignedDelegateID string
}

// NewProject creates a new Project instance
func NewProject(id, name, description string, tags []string) *Project {
	return &Project{
		ID:                 id,
		Name:               name,
		Description:        description,
		Tags:               tags,
		Status:             "pending",
		AssignedDelegateID: "",
	}
}

// IsValid checks if the project has the required fields
func (p *Project) IsValid() bool {
	if strings.TrimSpace(p.ID) == "" {
		return false
	}
	if strings.TrimSpace(p.Name) == "" {
		return false
	}
	return true
}
