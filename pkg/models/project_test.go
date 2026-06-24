package models

import "testing"

func TestNewProject(t *testing.T) {
	p := NewProject("proj-1", "Test Project", "A project for testing", []string{"test", "go"})

	if p.ID != "proj-1" {
		t.Errorf("Expected ID 'proj-1', got '%s'", p.ID)
	}
	if p.Name != "Test Project" {
		t.Errorf("Expected Name 'Test Project', got '%s'", p.Name)
	}
	if p.Status != "pending" {
		t.Errorf("Expected Status 'pending', got '%s'", p.Status)
	}
	if len(p.Tags) != 2 {
		t.Errorf("Expected 2 tags, got %d", len(p.Tags))
	}
}

func TestProjectIsValid(t *testing.T) {
	tests := []struct {
		name    string
		project *Project
		want    bool
	}{
		{
			name:    "Valid Project",
			project: NewProject("proj-1", "Valid", "Desc", nil),
			want:    true,
		},
		{
			name:    "Empty ID",
			project: NewProject("", "Valid", "Desc", nil),
			want:    false,
		},
		{
			name:    "Empty Name",
			project: NewProject("proj-2", "", "Desc", nil),
			want:    false,
		},
		{
			name:    "Whitespace ID",
			project: NewProject("   ", "Valid", "Desc", nil),
			want:    false,
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := tt.project.IsValid(); got != tt.want {
				t.Errorf("Project.IsValid() = %v, want %v", got, tt.want)
			}
		})
	}
}
