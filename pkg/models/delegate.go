package models

import "strings"

// Delegate represents a worker or agent that can execute projects
type Delegate struct {
	ID              string
	Name            string
	Expertise       []string
	Availability    string
	CurrentWorkload int
}

// NewDelegate creates a new Delegate instance
func NewDelegate(id, name string, expertise []string) *Delegate {
	return &Delegate{
		ID:              id,
		Name:            name,
		Expertise:       expertise,
		Availability:    "available",
		CurrentWorkload: 0,
	}
}

// IsValid checks if the delegate has the required fields
func (d *Delegate) IsValid() bool {
	if strings.TrimSpace(d.ID) == "" {
		return false
	}
	if strings.TrimSpace(d.Name) == "" {
		return false
	}
	return true
}
