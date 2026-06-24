package models

import "testing"

func TestNewDelegate(t *testing.T) {
	d := NewDelegate("del-1", "Alice", []string{"go", "backend"})

	if d.ID != "del-1" {
		t.Errorf("Expected ID 'del-1', got '%s'", d.ID)
	}
	if d.Name != "Alice" {
		t.Errorf("Expected Name 'Alice', got '%s'", d.Name)
	}
	if d.Availability != "available" {
		t.Errorf("Expected Availability 'available', got '%s'", d.Availability)
	}
	if d.CurrentWorkload != 0 {
		t.Errorf("Expected CurrentWorkload 0, got %d", d.CurrentWorkload)
	}
	if len(d.Expertise) != 2 {
		t.Errorf("Expected 2 expertise items, got %d", len(d.Expertise))
	}
}

func TestDelegateIsValid(t *testing.T) {
	tests := []struct {
		name     string
		delegate *Delegate
		want     bool
	}{
		{
			name:     "Valid Delegate",
			delegate: NewDelegate("del-1", "Alice", nil),
			want:     true,
		},
		{
			name:     "Empty ID",
			delegate: NewDelegate("", "Alice", nil),
			want:     false,
		},
		{
			name:     "Empty Name",
			delegate: NewDelegate("del-2", "", nil),
			want:     false,
		},
		{
			name:     "Whitespace Name",
			delegate: NewDelegate("del-3", "   ", nil),
			want:     false,
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := tt.delegate.IsValid(); got != tt.want {
				t.Errorf("Delegate.IsValid() = %v, want %v", got, tt.want)
			}
		})
	}
}
