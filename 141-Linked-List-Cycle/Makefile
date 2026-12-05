NAME	=	LinkedListCycle

SRC_DIR	=	.
SRC_F	=	main.cpp \
			linkedlistcycle.cpp
OBJ_DIR	=	.
OBJ		=	$(patsubst %.cpp, $(OBJ_DIR)/%.o, $(SRC_F))

CC		=	c++
CFLAGS	=	-g -Wall -Wextra -Werror -std=c++98

INC_DIR	=	.
DEP		=	$(wildcard $(patsubst %.cpp,$(INC_DIR)/%.hpp, $(DRC_F)))
IFLAGS	=	-I$(INC_DIR)

$(NAME): $(OBJ)
	$(CC) $(CFLAGS) $(OBJ) -o $@

$(OBJ_DIR)/%.o: $(SRC_DIR)/%.cpp $(DEP)
	@mkdir -p $(OBJ_DIR)
	$(CC) $(CFLAGS) $(IFLAGS) -c $< -o $@

.PHONY: all clean fclean re

all: $(NAME)

clean:
	rm -rf $(OBJ_DIR)

fclean: clean
	rm -f $(NAME)

re: fclean all
